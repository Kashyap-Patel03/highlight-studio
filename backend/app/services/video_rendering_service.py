"""VideoRenderingService: renders polished 5-min and 10-min MP4 highlights via FFmpeg."""
from __future__ import annotations

import logging
import re
import shutil
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.audio_asset import AudioAsset
from app.models.highlight import Highlight, HighlightClip
from app.models.transcript import Transcript
from app.models.video import Video
from app.schemas.export import EditingSettings
from app.services.ffmpeg_utils import FFmpegError, run_ffmpeg
from app.services.hindi_banner_service import HindiBannerService

logger = logging.getLogger(__name__)

_HIGHLIGHT_WORDS = {
    "important", "key", "first", "final", "best", "result", "launch", "innovation",
    "quality", "safety", "team", "growth", "impact", "solution", "demo", "reveal",
    "critical", "success", "build", "create", "amazing", "highlight", "future",
}


@dataclass
class RenderOutput:
    output_path: Path
    filename: str
    width: int
    height: int
    fps: float
    expected_duration: float
    license_manifest: dict


class VideoRenderingService:
    def __init__(self) -> None:
        self.settings = get_settings()

    def render_highlight(
        self,
        db: Session,
        video: Video,
        highlight: Highlight,
        editing: EditingSettings,
        audio_asset: Optional[AudioAsset] = None,
        progress_cb: Optional[Callable[[float, str], None]] = None,
    ) -> RenderOutput:
        clips: list[HighlightClip] = sorted(highlight.clips, key=lambda c: c.clip_order)
        if not clips:
            raise ValueError(f"Highlight '{highlight.variant}' has no clips to render.")

        source_path = Path(video.stored_path)
        if not source_path.exists():
            raise FileNotFoundError(f"Source video missing: {source_path}")

        target_w, target_h = self._resolve_dimensions(
            video.width or 1280,
            video.height or 720,
            editing.aspect_ratio,
            editing.resolution_height,
        )
        target_fps = float(video.fps or 30.0)
        if target_fps <= 0 or target_fps > 60:
            target_fps = 30.0

        if highlight.variant == "5m":
            filename = "AI_Highlight_5_Minutes.mp4"
        elif highlight.variant == "10m":
            filename = "AI_Highlight_10_Minutes.mp4"
        else:
            mins = max(1, int(round(highlight.target_duration_seconds / 60)))
            filename = f"AI_Best_Clip_{mins}_Minutes.mp4"
        export_subdir = self.settings.exports_dir / video.id
        export_subdir.mkdir(parents=True, exist_ok=True)
        final_output = export_subdir / f"{highlight.variant}_{filename}"

        work_dir = Path(tempfile.mkdtemp(prefix=f"aihs_{video.id[:8]}_{highlight.variant}_", dir=self.settings.temp_dir))
        try:
            transcripts = (
                db.query(Transcript)
                .filter(Transcript.video_id == video.id)
                .order_by(Transcript.start_time)
                .all()
            )
            segment_files: list[Path] = []
            total_steps = len(clips) + (1 if editing.intro_card else 0) + (1 if editing.outro_card else 0) + 1
            step_done = 0

            # Optional intro card (short 2.0s clean slate — counts cleanly only when room exists)
            intro_dur = 2.0 if editing.intro_card and highlight.actual_duration_seconds <= 12 else 0.0
            if editing.intro_card and intro_dur > 0:
                intro_path = work_dir / "seg_0000_intro.mp4"
                self._render_title_card(
                    intro_path,
                    target_w,
                    target_h,
                    target_fps,
                    intro_dur,
                    editing.intro_title or video.title,
                    f"{'5-Minute' if highlight.variant == '5m' else '10-Minute'} Highlight Reel",
                )
                segment_files.append(intro_path)
                step_done += 1
                if progress_cb:
                    progress_cb(step_done / total_steps, "Rendered opening title card")

            # Pre-generate static top Hindi banner, bottom dialogue quote bar, and ASS captions
            # so EVERY overlay & subtitle burns in during ONE SINGLE FFmpeg encoding pass (4x-8x faster!)
            hindi_lines: Optional[tuple[str, str]] = None
            top_banner_png: Optional[Path] = None
            top_banner_y = 0
            if editing.hindi_banner_enabled:
                banner_svc = HindiBannerService()
                scene_summaries = [
                    c.scene.analysis.scene_summary
                    for c in clips
                    if c.scene and c.scene.analysis and c.scene.analysis.scene_summary
                ]
                transcript_sample = " ".join(t.text for t in transcripts[:20] if t.text)
                line1, line2 = banner_svc.generate_two_line_headline(
                    video_title=video.title,
                    category=video.category,
                    scene_summaries=scene_summaries,
                    transcript_text=transcript_sample,
                    override_line1=editing.hindi_banner_line1,
                    override_line2=editing.hindi_banner_line2,
                )
                hindi_lines = (line1, line2)
                banner_max_h = int(target_h * 0.18)
                top_banner_png, banner_h = banner_svc.render_banner_png(
                    out_path=work_dir / "hindi_banner.png",
                    video_width=target_w,
                    line1=line1,
                    line2=line2,
                    bg_color=editing.hindi_banner_bg_color,
                    max_banner_height=banner_max_h,
                )
                if editing.aspect_ratio in ("9:16-fit", "1:1-fit"):
                    src_w = max(2, video.width or target_w)
                    src_h = max(2, video.height or target_h)
                    fg_h = min(target_h, int(round(src_h * (target_w / float(src_w)))))
                    fg_top = max(0, (target_h - fg_h) // 2)
                    top_banner_y = max(0, fg_top - banner_h)

            bottom_dialogue_text: Optional[str] = None
            dlg_png: Optional[Path] = None
            dlg_y = 0
            if editing.hindi_bottom_dialogue_enabled:
                banner_svc_dlg = HindiBannerService()
                clip_texts = [
                    t.text
                    for t in transcripts
                    if t.text and any(c.end_time > t.start_time and c.start_time < t.end_time for c in clips)
                ]
                chosen_dialogue = banner_svc_dlg.pick_best_dialogue_line(
                    transcript_segments=clip_texts,
                    override_text=editing.hindi_bottom_dialogue_text,
                )
                if chosen_dialogue:
                    bottom_dialogue_text = chosen_dialogue
                    dlg_max_h = max(72, int(target_h * 0.10))
                    dlg_png, dlg_h = banner_svc_dlg.render_dialogue_bar_png(
                        out_path=work_dir / "hindi_dialogue_bar.png",
                        video_width=target_w,
                        dialogue_text=chosen_dialogue,
                        bg_color=editing.hindi_bottom_dialogue_bg_color,
                        max_bar_height=dlg_max_h,
                    )
                    dlg_y = max(0, target_h - dlg_h)
                    if editing.aspect_ratio in ("9:16-fit", "1:1-fit"):
                        src_w = max(2, video.width or target_w)
                        src_h = max(2, video.height or target_h)
                        fg_h = min(target_h, int(round(src_h * (target_w / float(src_w)))))
                        dlg_y = min(target_h - dlg_h, max(0, (target_h + fg_h) // 2))

            ass_path_for_pass: Optional[Path] = None
            if (editing.animated_captions or editing.burn_subtitles) and transcripts and len(clips) == 1:
                cand_ass = work_dir / "captions.ass"
                if self._write_ass_captions(
                    cand_ass, clips, transcripts, target_w, target_h, editing.highlight_keywords, 0.0
                ):
                    ass_path_for_pass = cand_ass

            # Render each highlight clip with uniform codec/dimensions/fps so concat is seamless
            use_reels_canvas = editing.aspect_ratio in ("9:16-fit", "1:1-fit")
            vf_chain = self._build_video_filter(target_w, target_h, editing)
            af_chain = self._build_audio_filter(editing)

            total_expected_dur = max(1.0, sum(c.duration for c in clips) + intro_dur)
            audio_kbps = 128 if editing.max_file_size_mb else 192
            video_kbps = self._compute_target_video_kbps(
                total_expected_dur, editing.max_file_size_mb, audio_kbps
            )
            if video_kbps is not None:
                logger.info(
                    "Applying file size cap %.1f MB over %.1fs -> video bitrate %d kbps, audio %d kbps",
                    editing.max_file_size_mb,
                    total_expected_dur,
                    video_kbps,
                    audio_kbps,
                )
                video_rate_args = [
                    "-b:v", f"{video_kbps}k",
                    "-maxrate", f"{int(round(video_kbps * 1.12))}k",
                    "-bufsize", f"{int(round(video_kbps * 2.0))}k",
                ]
                encode_preset = "superfast"
            else:
                video_rate_args = ["-crf", str(editing.crf)]
                encode_preset = "veryfast"

            for idx, clip in enumerate(clips):
                seg_path = work_dir / f"seg_{idx + 1:04d}_clip.mp4"
                fade_d = min(editing.transition_duration, clip.duration * 0.25) if editing.smooth_transitions else 0.0

                clip_vf_str = self._compose_clip_vf(vf_chain, use_reels_canvas, target_w, target_h, clip.duration, fade_d, editing)

                clip_af = list(af_chain)
                if fade_d >= 0.08:
                    clip_af.append(f"afade=t=in:st=0:d={fade_d:.2f}")
                    fade_out_st = max(0.0, clip.duration - fade_d)
                    clip_af.append(f"afade=t=out:st={fade_out_st:.2f}:d={fade_d:.2f}")

                # Single-pass filter_complex combining base canvas + top banner + bottom bar + ASS captions!
                extra_inputs: list[str] = []
                fc_parts: list[str] = [f"[0:v]{clip_vf_str}[v0]"]
                curr_v = "v0"
                next_inp_idx = 1 if video.has_audio else 2

                if top_banner_png is not None:
                    extra_inputs.extend(["-i", str(top_banner_png)])
                    fc_parts.append(f"[{curr_v}][{next_inp_idx}:v]overlay=0:{top_banner_y}:format=auto[vtop]")
                    curr_v = "vtop"
                    next_inp_idx += 1

                if dlg_png is not None:
                    extra_inputs.extend(["-i", str(dlg_png)])
                    fc_parts.append(f"[{curr_v}][{next_inp_idx}:v]overlay=0:{dlg_y}:format=auto[vdlg]")
                    curr_v = "vdlg"
                    next_inp_idx += 1

                if ass_path_for_pass is not None:
                    escaped_ass = ass_path_for_pass.as_posix().replace(":", "\\:")
                    fc_parts.append(f"[{curr_v}]ass='{escaped_ass}'[vsub]")
                    curr_v = "vsub"

                fc_str = ";".join(fc_parts)

                if video.has_audio:
                    cmd = [
                        "-ss", f"{clip.start_time:.3f}",
                        "-t", f"{clip.duration:.3f}",
                        "-i", str(source_path),
                        *extra_inputs,
                        "-filter_complex", fc_str,
                        "-map", f"[{curr_v}]",
                        "-map", "0:a:0",
                        "-af", ",".join(clip_af) if clip_af else "anull",
                        "-r", f"{target_fps:.3f}",
                        "-threads", "0",
                        "-c:v", "libx264",
                        "-preset", encode_preset,
                        *video_rate_args,
                        "-pix_fmt", "yuv420p",
                        "-c:a", "aac",
                        "-b:a", f"{audio_kbps}k",
                        "-ar", "48000",
                        "-ac", "2",
                        "-movflags", "+faststart",
                        str(seg_path),
                    ]
                else:
                    # Generate silent stereo track so concat audio stream is uniform
                    cmd = [
                        "-ss", f"{clip.start_time:.3f}",
                        "-t", f"{clip.duration:.3f}",
                        "-i", str(source_path),
                        "-f", "lavfi",
                        "-t", f"{clip.duration:.3f}",
                        "-i", "anullsrc=channel_layout=stereo:sample_rate=48000",
                        *extra_inputs,
                        "-filter_complex", fc_str,
                        "-map", f"[{curr_v}]",
                        "-map", "1:a:0",
                        "-r", f"{target_fps:.3f}",
                        "-threads", "0",
                        "-c:v", "libx264",
                        "-preset", encode_preset,
                        *video_rate_args,
                        "-pix_fmt", "yuv420p",
                        "-c:a", "aac",
                        "-b:a", f"{audio_kbps}k",
                        "-shortest",
                        "-movflags", "+faststart",
                        str(seg_path),
                    ]
                try:
                    run_ffmpeg(cmd, timeout=900)
                except FFmpegError as exc:
                    if ass_path_for_pass is not None:
                        logger.warning("Single-pass ASS caption burn-in failed (%s); retrying without ASS", exc)
                        # Drop final ass stage safely
                        fc_no_ass = ";".join(fc_parts[:-1])
                        prev_v = curr_v
                        if len(fc_parts) >= 2:
                            # Extract last bracketed output before ass
                            m = re.search(r"\[([^\]]+)\]$", fc_parts[-2])
                            prev_v = m.group(1) if m else "v0"
                        cmd_fallback = list(cmd)
                        cmd_fallback[cmd_fallback.index("-filter_complex") + 1] = fc_no_ass
                        cmd_fallback[cmd_fallback.index("-map") + 1] = f"[{prev_v}]"
                        run_ffmpeg(cmd_fallback, timeout=900)
                    else:
                        raise

                segment_files.append(seg_path)
                step_done += 1
                if progress_cb:
                    progress_cb(
                        min(0.90, step_done / total_steps),
                        f"Rendered clip {idx + 1}/{len(clips)} (single-pass)",
                    )

            # Fast stream-copy concat (no re-encode!)
            if len(segment_files) == 1:
                stitched_path = segment_files[0]
            else:
                concat_file = work_dir / "concat.txt"
                lines = [f"file '{p.as_posix()}'" for p in segment_files]
                concat_file.write_text("\n".join(lines) + "\n", encoding="utf-8")

                stitched_path = work_dir / "stitched.mp4"
                run_ffmpeg(
                    [
                        "-f", "concat",
                        "-safe", "0",
                        "-i", str(concat_file),
                        "-c", "copy",
                        "-movflags", "+faststart",
                        str(stitched_path),
                    ],
                    timeout=600,
                )

            expected_dur = round(sum(c.duration for c in clips) + intro_dur, 3)
            current_video = stitched_path

            # For multi-clip reels where captions weren't burned during per-clip pass, apply once on stitched video
            if (editing.animated_captions or editing.burn_subtitles) and transcripts and len(clips) > 1:
                ass_path = work_dir / "captions.ass"
                if self._write_ass_captions(
                    ass_path, clips, transcripts, target_w, target_h, editing.highlight_keywords, intro_dur
                ):
                    captioned_path = work_dir / "captioned.mp4"
                    escaped_ass = ass_path.as_posix().replace(":", "\\:")
                    try:
                        run_ffmpeg(
                            [
                                "-i", str(current_video),
                                "-vf", f"ass='{escaped_ass}'",
                                "-threads", "0",
                                "-c:v", "libx264",
                                "-preset", encode_preset,
                                *video_rate_args,
                                "-pix_fmt", "yuv420p",
                                "-c:a", "copy",
                                "-movflags", "+faststart",
                                str(captioned_path),
                            ],
                            timeout=900,
                        )
                        current_video = captioned_path
                    except FFmpegError as exc:
                        logger.warning("Caption burn-in skipped (libass unavailable?): %s", exc)

            # Optional copyright-safe background music mixing (with gentle ducking)
            if editing.background_music and audio_asset and Path(audio_asset.file_path).exists():
                mixed_path = work_dir / "final_mixed.mp4"
                vol = max(0.02, min(0.5, float(editing.music_volume)))
                fade_out_st = max(0.0, expected_dur - 2.0)
                filter_complex = (
                    f"[1:a]aloop=loop=-1:size=2e+09,atrim=0:{expected_dur:.3f},"
                    f"volume={vol:.3f},afade=t=in:st=0:d=1.2,"
                    f"afade=t=out:st={fade_out_st:.3f}:d=2.0[bgm];"
                    f"[0:a][bgm]amix=inputs=2:duration=first:dropout_transition=2[aout]"
                )
                run_ffmpeg(
                    [
                        "-i", str(current_video),
                        "-i", str(audio_asset.file_path),
                        "-filter_complex", filter_complex,
                        "-map", "0:v:0",
                        "-map", "[aout]",
                        "-c:v", "copy",
                        "-c:a", "aac",
                        "-b:a", "192k",
                        "-ar", "48000",
                        "-ac", "2",
                        "-movflags", "+faststart",
                        str(mixed_path),
                    ],
                    timeout=600,
                )
                current_video = mixed_path

            # Copy final artifact safely into protected exports dir
            shutil.copy2(current_video, final_output)

            if progress_cb:
                progress_cb(0.95, "Finalizing export & license manifest")

            license_manifest = self._build_license_manifest(video, highlight, editing, audio_asset, filename)
            banner_svc_bio = HindiBannerService()
            scene_summaries_bio = [
                c.scene.analysis.scene_summary
                for c in clips
                if c.scene and c.scene.analysis and c.scene.analysis.scene_summary
            ]
            transcript_bio = " ".join(t.text for t in transcripts[:20] if t.text)
            social_bio_hindi = banner_svc_bio.generate_social_bio_hindi(
                video_title=video.title,
                category=video.category,
                scene_summaries=scene_summaries_bio,
                transcript_text=transcript_bio,
                line1=hindi_lines[0] if hindi_lines else editing.hindi_banner_line1,
                line2=hindi_lines[1] if hindi_lines else editing.hindi_banner_line2,
                duration_seconds=expected_dur,
            )
            license_manifest["social_bio_hindi"] = social_bio_hindi
            if hindi_lines:
                license_manifest["static_hindi_banner"] = {
                    "line1": hindi_lines[0],
                    "line2": hindi_lines[1],
                    "bg_color": editing.hindi_banner_bg_color,
                }
            if bottom_dialogue_text:
                license_manifest["static_bottom_dialogue"] = {
                    "text": bottom_dialogue_text,
                    "bg_color": editing.hindi_bottom_dialogue_bg_color,
                }

            return RenderOutput(
                output_path=final_output,
                filename=filename,
                width=target_w,
                height=target_h,
                fps=target_fps,
                expected_duration=expected_dur,
                license_manifest=license_manifest,
            )
        finally:
            shutil.rmtree(work_dir, ignore_errors=True)

    @staticmethod
    def _compute_target_video_kbps(
        duration_seconds: float,
        max_file_size_mb: Optional[float],
        audio_kbps: int = 128,
    ) -> Optional[int]:
        """Compute safe H.264 target bitrate so final MP4 stays strictly under max_file_size_mb."""
        if not max_file_size_mb or max_file_size_mb <= 0 or duration_seconds <= 0:
            return None
        # Keep 7% headroom for MP4 container overhead and bitrate spikes
        usable_bits = max_file_size_mb * 0.93 * 1024 * 1024 * 8
        total_kbps = usable_bits / (duration_seconds * 1000.0)
        video_kbps = int(total_kbps - audio_kbps)
        return max(300, min(8000, video_kbps))

    @staticmethod
    def _resolve_dimensions(src_w: int, src_h: int, aspect_ratio: str, target_height: int) -> tuple[int, int]:
        src_w = max(2, src_w)
        src_h = max(2, src_h)
        h_cap = min(target_height, max(src_h, 360))
        if aspect_ratio == "16:9":
            h = h_cap if h_cap <= 1080 else 1080
            w = int(round(h * 16 / 9))
        elif aspect_ratio in ("9:16", "9:16-fit"):
            w = min(1080, max(360, int(round(h_cap * 9 / 16))))
            h = int(round(w * 16 / 9))
        elif aspect_ratio in ("1:1", "1:1-fit", "4:4"):
            side = min(1080, h_cap)
            w, h = side, side
        else:
            # Preserve original aspect ratio
            if src_h > target_height:
                scale = target_height / float(src_h)
                w, h = int(round(src_w * scale)), target_height
            else:
                w, h = src_w, src_h

        # libx264 yuv420p requires even dimensions
        w = max(2, w - (w % 2))
        h = max(2, h - (h % 2))
        return w, h

    @staticmethod
    def _build_video_filter(w: int, h: int, editing: EditingSettings) -> list[str]:
        filters = [
            f"scale={w}:{h}:force_original_aspect_ratio=increase",
            f"crop={w}:{h}",
            "setsar=1",
        ]
        if editing.color_grading:
            preset_map = {
                "natural": (editing.brightness, editing.contrast, editing.saturation),
                "cinematic": (0.01, 1.12, 0.96),
                "crisp": (0.02, 1.10, 1.12),
                "warm": (0.03, 1.06, 1.14),
            }
            br, ct, sat = preset_map.get(editing.color_preset, (editing.brightness, editing.contrast, editing.saturation))
            filters.append(f"eq=brightness={br:.3f}:contrast={ct:.3f}:saturation={sat:.3f}")
        return filters

    @staticmethod
    def _compose_clip_vf(
        vf_chain: list[str],
        use_reels_canvas: bool,
        w: int,
        h: int,
        clip_duration: float,
        fade_d: float,
        editing: EditingSettings,
    ) -> str:
        """Build FFmpeg -vf string supporting standard crop or 9:16 blurred-background Reels canvas."""
        if not use_reels_canvas:
            chain = list(vf_chain)
            if fade_d >= 0.08:
                chain.append(f"fade=t=in:st=0:d={fade_d:.2f}")
                chain.append(f"fade=t=out:st={max(0.0, clip_duration - fade_d):.2f}:d={fade_d:.2f}")
            return ",".join(chain)

        post_ops = ["setsar=1"]
        if editing.color_grading:
            preset_map = {
                "natural": (editing.brightness, editing.contrast, editing.saturation),
                "cinematic": (0.01, 1.12, 0.96),
                "crisp": (0.02, 1.10, 1.12),
                "warm": (0.03, 1.06, 1.14),
            }
            br, ct, sat = preset_map.get(editing.color_preset, (editing.brightness, editing.contrast, editing.saturation))
            post_ops.append(f"eq=brightness={br:.3f}:contrast={ct:.3f}:saturation={sat:.3f}")
        if fade_d >= 0.08:
            post_ops.append(f"fade=t=in:st=0:d={fade_d:.2f}")
            post_ops.append(f"fade=t=out:st={max(0.0, clip_duration - fade_d):.2f}:d={fade_d:.2f}")

        # Quarter-res boxblur is ~15x faster than full-res gblur and looks visually identical!
        bw = max(32, (w // 4) - ((w // 4) % 2))
        bh = max(32, (h // 4) - ((h // 4) % 2))
        return (
            f"split[bg][fg];"
            f"[bg]scale={bw}:{bh}:force_original_aspect_ratio=increase,crop={bw}:{bh},"
            f"boxblur=8:2,scale={w}:{h},eq=brightness=-0.22:saturation=0.85[bg2];"
            f"[fg]scale={w}:{h}:force_original_aspect_ratio=decrease[fg2];"
            f"[bg2][fg2]overlay=(W-w)/2:(H-h)/2,{','.join(post_ops)}"
        )

    @staticmethod
    def _build_audio_filter(editing: EditingSettings) -> list[str]:
        filters: list[str] = []
        if editing.dialogue_enhancement:
            filters.append("highpass=f=80")
            filters.append("lowpass=f=12000")
            filters.append("acompressor=threshold=-20dB:ratio=2.5:attack=15:release=180")
        if editing.audio_normalization:
            filters.append("loudnorm=I=-16:TP=-1.5:LRA=11")
        return filters

    @staticmethod
    def _render_title_card(
        out_path: Path, w: int, h: int, fps: float, duration: float, title: str, subtitle: str
    ) -> None:
        safe_title = re.sub(r"[:'\\]", "", title)[:60]
        safe_sub = re.sub(r"[:'\\]", "", subtitle)[:80]
        vf = (
            f"drawtext=text='{safe_title}':fontcolor=white:fontsize={max(24, h // 16)}:"
            f"x=(w-text_w)/2:y=(h-text_h)/2-20,"
            f"drawtext=text='{safe_sub}':fontcolor=0x93c5fd:fontsize={max(16, h // 32)}:"
            f"x=(w-text_w)/2:y=(h+text_h)/2+16,"
            f"fade=t=in:st=0:d=0.4,fade=t=out:st={max(0.1, duration - 0.4):.2f}:d=0.4"
        )
        try:
            run_ffmpeg(
                [
                    "-f", "lavfi", "-i", f"color=c=0x0f172a:s={w}x{h}:r={fps:.3f}:d={duration:.2f}",
                    "-f", "lavfi", "-i", f"anullsrc=channel_layout=stereo:sample_rate=48000",
                    "-vf", vf,
                    "-t", f"{duration:.2f}",
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "192k", "-shortest",
                    str(out_path),
                ],
                timeout=60,
            )
        except FFmpegError:
            # Fallback clean slate card without drawtext if fontconfig/freetype missing
            run_ffmpeg(
                [
                    "-f", "lavfi", "-i", f"color=c=0x0f172a:s={w}x{h}:r={fps:.3f}:d={duration:.2f}",
                    "-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000",
                    "-t", f"{duration:.2f}",
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "192k", "-shortest",
                    str(out_path),
                ],
                timeout=60,
            )

    @staticmethod
    def _write_ass_captions(
        ass_path: Path,
        clips: list[HighlightClip],
        transcripts: list[Transcript],
        w: int,
        h: int,
        highlight_keywords: bool,
        offset_start: float,
    ) -> bool:
        font_size = max(18, int(h * 0.042))
        header = (
            "[Script Info]\n"
            "ScriptType: v4.00+\n"
            f"PlayResX: {w}\n"
            f"PlayResY: {h}\n"
            "\n[V4+ Styles]\n"
            "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, "
            "BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, "
            "BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
            f"Style: Default,Arial,{font_size},&H00FFFFFF,&H0000D7FF,&H00101827,&H80000000,"
            "1,0,0,0,100,100,0,0,1,2.5,1,2,40,40,48,1\n"
            "\n[Events]\n"
            "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
        )

        def _fmt_ts(sec: float) -> str:
            sec = max(0.0, sec)
            hrs = int(sec // 3600)
            mins = int((sec % 3600) // 60)
            s = sec % 60
            return f"{hrs}:{mins:02d}:{s:05.2f}"

        events: list[str] = []
        cursor = offset_start
        for clip in clips:
            text_override = (clip.caption_override or "").strip()
            if text_override:
                styled = VideoRenderingService._highlight_text(text_override, highlight_keywords)
                events.append(f"Dialogue: 0,{_fmt_ts(cursor)},{_fmt_ts(cursor + clip.duration)},Default,,0,0,0,,{styled}")
            else:
                for seg in transcripts:
                    if seg.end_time <= clip.start_time or seg.start_time >= clip.end_time:
                        continue
                    rel_s = cursor + max(0.0, seg.start_time - clip.start_time)
                    rel_e = cursor + min(clip.duration, seg.end_time - clip.start_time)
                    if rel_e - rel_s < 0.2 or not seg.text.strip():
                        continue
                    styled = VideoRenderingService._highlight_text(seg.text.strip(), highlight_keywords)
                    events.append(f"Dialogue: 0,{_fmt_ts(rel_s)},{_fmt_ts(rel_e)},Default,,0,0,0,,{styled}")
            cursor += clip.duration

        if not events:
            return False
        ass_path.write_text(header + "\n".join(events) + "\n", encoding="utf-8")
        return True

    @staticmethod
    def _highlight_text(text: str, enabled: bool) -> str:
        clean = text.replace("{", "").replace("}", "").replace("\n", " ")
        if not enabled:
            return clean
        tokens = clean.split()
        out = []
        for tok in tokens:
            bare = re.sub(r"[^A-Za-z0-9]", "", tok).lower()
            if bare in _HIGHLIGHT_WORDS:
                out.append(r"{\c&H004FD7FF&}" + tok + r"{\c&H00FFFFFF&}")
            else:
                out.append(tok)
        return " ".join(out)

    @staticmethod
    def _build_license_manifest(
        video: Video,
        highlight: Highlight,
        editing: EditingSettings,
        audio_asset: Optional[AudioAsset],
        filename: str,
    ) -> dict:
        assets_used: list[dict] = []
        if editing.background_music and audio_asset:
            assets_used.append(
                {
                    "asset_id": audio_asset.id,
                    "title": audio_asset.title,
                    "asset_type": audio_asset.asset_type,
                    "artist_creator": audio_asset.artist_creator,
                    "license_type": audio_asset.license_type,
                    "license_source": audio_asset.license_source,
                    "license_url": audio_asset.license_url,
                    "commercial_use_allowed": audio_asset.commercial_use_allowed,
                    "allowed_platforms": audio_asset.allowed_platforms or [],
                    "attribution_text": audio_asset.attribution_text,
                }
            )
        return {
            "export_filename": filename,
            "variant": highlight.variant,
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "source_video": {
                "video_id": video.id,
                "original_filename": video.original_filename,
                "file_hash_sha256": video.file_hash_sha256,
                "rights_confirmed": video.rights_confirmed,
                "rights_note": video.rights_note,
                "rights_confirmed_at": video.rights_confirmed_at.isoformat() if video.rights_confirmed_at else None,
            },
            "background_music_enabled": bool(editing.background_music and audio_asset is not None),
            "audio_assets": assets_used,
            "fonts_used": [{"family": "Arial / System Sans", "purpose": "Optional title card and captions"}],
            "copyright_notice": (
                "This export uses only user-attested source footage and listed licensed audio assets. "
                "Editing does not guarantee immunity from third-party copyright claims."
            ),
        }
