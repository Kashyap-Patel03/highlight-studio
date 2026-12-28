"""HighlightSelectionService: duration-aware optimization for exact 5-min (300s) and 10-min (600s) reels."""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Optional

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.highlight import Highlight, HighlightClip
from app.models.scene import Scene
from app.models.transcript import Transcript
from app.services.transcription_service import TranscriptionService

logger = logging.getLogger(__name__)


@dataclass
class SelectedClipCandidate:
    scene: Scene
    start_time: float
    end_time: float
    score: float
    role: str
    reason: str

    @property
    def duration(self) -> float:
        return round(max(0.0, self.end_time - self.start_time), 3)


class HighlightSelectionService:
    def __init__(self) -> None:
        self.settings = get_settings()

    def generate_both_highlights(
        self,
        db: Session,
        video_id: str,
        scenes: list[Scene],
        transcripts: list[Transcript],
        video_duration: float,
        skip_start_seconds: Optional[float] = None,
        skip_end_seconds: Optional[float] = None,
    ) -> dict[str, Highlight]:
        short_target = self.settings.short_highlight_seconds  # 300s
        ext_target = self.settings.extended_highlight_seconds  # 600s
        skip_start = self.settings.skip_start_seconds if skip_start_seconds is None else max(0.0, float(skip_start_seconds))
        skip_end = self.settings.skip_end_seconds if skip_end_seconds is None else max(0.0, float(skip_end_seconds))

        # 1. Select 5-minute core highlights
        short_hl, short_scene_ids = self._build_variant(
            db=db,
            video_id=video_id,
            variant="5m",
            target_seconds=short_target,
            scenes=scenes,
            transcripts=transcripts,
            video_duration=video_duration,
            must_include_scene_ids=set(),
            skip_start_seconds=skip_start,
            skip_end_seconds=skip_end,
        )

        # 2. Select 10-minute extended highlights incorporating 5-minute core + supporting context
        ext_hl, _ = self._build_variant(
            db=db,
            video_id=video_id,
            variant="10m",
            target_seconds=ext_target,
            scenes=scenes,
            transcripts=transcripts,
            video_duration=video_duration,
            must_include_scene_ids=short_scene_ids,
            skip_start_seconds=skip_start,
            skip_end_seconds=skip_end,
        )

        return {"5m": short_hl, "10m": ext_hl}

    def regenerate_variant(
        self,
        db: Session,
        video_id: str,
        variant: str,
        scenes: list[Scene],
        transcripts: list[Transcript],
        video_duration: float,
        target_seconds: Optional[int] = None,
        prefer_chronological: bool = True,
        max_repetition_risk: float = 68.0,
    ) -> Highlight:
        default_target = (
            self.settings.short_highlight_seconds
            if variant == "5m"
            else self.settings.extended_highlight_seconds
        )
        target = target_seconds or default_target

        must_include: set[str] = set()
        if variant == "10m":
            short_hl = (
                db.query(Highlight)
                .filter(Highlight.video_id == video_id, Highlight.variant == "5m")
                .first()
            )
            if short_hl:
                must_include = {c.scene_id for c in short_hl.clips if c.scene_id}

        hl, _ = self._build_variant(
            db=db,
            video_id=video_id,
            variant=variant,
            target_seconds=target,
            scenes=scenes,
            transcripts=transcripts,
            video_duration=video_duration,
            must_include_scene_ids=must_include,
            prefer_chronological=prefer_chronological,
            max_repetition_risk=max_repetition_risk,
        )
        return hl

    def _build_variant(
        self,
        db: Session,
        video_id: str,
        variant: str,
        target_seconds: int,
        scenes: list[Scene],
        transcripts: list[Transcript],
        video_duration: float,
        must_include_scene_ids: set[str],
        prefer_chronological: bool = True,
        max_repetition_risk: float = 68.0,
        skip_start_seconds: Optional[float] = None,
        skip_end_seconds: Optional[float] = None,
    ) -> tuple[Highlight, set[str]]:
        if not scenes:
            raise ValueError("Cannot generate highlights without analyzed scenes.")

        # Apply configurable intro + outro trim (keep ONLY main middle content when video is long enough)
        raw_skip_start = self.settings.skip_start_seconds if skip_start_seconds is None else max(0.0, float(skip_start_seconds))
        raw_skip_end = self.settings.skip_end_seconds if skip_end_seconds is None else max(0.0, float(skip_end_seconds))
        if video_duration > raw_skip_start + raw_skip_end + 30.0:
            effective_skip = raw_skip_start
            effective_end = video_duration - raw_skip_end
        elif video_duration > raw_skip_start + 30.0:
            effective_skip = raw_skip_start
            effective_end = video_duration
        else:
            effective_skip = 0.0
            effective_end = video_duration

        usable_scenes = [
            s for s in scenes
            if s.end_time > effective_skip + 1.5 and s.start_time < effective_end - 1.5
        ]
        if not usable_scenes:
            usable_scenes = list(scenes)
            effective_skip = 0.0
            effective_end = video_duration

        # Compute adjusted utility score per scene (score minus repetition penalty)
        ranked = self._score_candidates(
            usable_scenes,
            transcripts,
            video_duration,
            max_repetition_risk,
            min_start_time=effective_skip,
            max_end_time=effective_end,
        )
        total_available = sum(
            max(0.0, min(s.end_time, effective_end) - max(s.start_time, effective_skip))
            for s in usable_scenes
        )

        chosen_map: dict[str, SelectedClipCandidate] = {}
        current_total = 0.0

        def _add_candidate(cand: SelectedClipCandidate, max_dur: Optional[float] = None) -> bool:
            nonlocal current_total
            if cand.scene.id in chosen_map:
                return False
            s_t, e_t = cand.start_time, cand.end_time
            if max_dur is not None and (e_t - s_t) > max_dur:
                e_t = round(s_t + max_dur, 3)
            if e_t - s_t < 1.5:
                return False
            chosen_map[cand.scene.id] = SelectedClipCandidate(
                scene=cand.scene,
                start_time=s_t,
                end_time=e_t,
                score=cand.score,
                role=cand.role,
                reason=cand.reason,
            )
            current_total = sum(c.duration for c in chosen_map.values())
            return True

        # Step A: Include mandatory core scenes (e.g., 5m core inside 10m extended cut)
        for cand in ranked:
            if cand.scene.id in must_include_scene_ids:
                remaining = target_seconds - current_total
                if remaining <= 0.5:
                    break
                role = cand.role if cand.role in ("opening", "ending") else "core"
                cand.role = role
                _add_candidate(cand, max_dur=remaining)

        # Step B: Ensure strong opening hook & closing takeaway strictly inside [effective_skip, effective_end]
        post_skip_span = max(1.0, effective_end - effective_skip)
        opening_pool = [
            c for c in ranked
            if c.scene.start_time <= effective_skip + post_skip_span * 0.15 and c.scene.id not in chosen_map
        ]
        if opening_pool and not any(c.role == "opening" for c in chosen_map.values()):
            best_open = max(opening_pool, key=lambda c: c.score)
            if current_total + min(best_open.duration, max(0.0, target_seconds - current_total)) <= target_seconds + 0.01:
                best_open.role = "opening"
                _add_candidate(best_open, max_dur=max(0.0, target_seconds - current_total))

        closing_pool = [
            c for c in ranked
            if c.scene.end_time >= effective_end - post_skip_span * 0.15 and c.scene.id not in chosen_map
        ]
        if closing_pool and not any(c.role == "ending" for c in chosen_map.values()):
            best_close = max(closing_pool, key=lambda c: c.score)
            if current_total + min(best_close.duration, max(0.0, target_seconds - current_total)) <= target_seconds + 0.01:
                best_close.role = "ending"
                _add_candidate(best_close, max_dur=max(0.0, target_seconds - current_total))

        # Step C: Fill remaining budget by highest utility score (skip overly repetitive first, relax if needed)
        for pass_idx in (0, 1):
            for cand in ranked:
                if current_total >= target_seconds - 0.1:
                    break
                if cand.scene.id in chosen_map:
                    continue
                rep = cand.scene.analysis.repetition_risk if cand.scene.analysis else 0.0
                if pass_idx == 0 and rep > max_repetition_risk:
                    continue

                remaining = target_seconds - current_total
                if cand.duration <= remaining:
                    cand.role = "support" if must_include_scene_ids else "core"
                    _add_candidate(cand)
                elif remaining >= 2.5:
                    # Trim cleanly to fit exact target duration while respecting sentence boundaries
                    trimmed_end = min(cand.end_time, cand.start_time + remaining)
                    s_snapped, e_snapped = TranscriptionService.snap_to_sentence_boundaries(
                        cand.start_time, trimmed_end, transcripts,
                        min_bound=cand.scene.start_time, max_bound=cand.scene.end_time, max_pad=1.0
                    )
                    if 2.0 <= (e_snapped - s_snapped) <= remaining + 0.2:
                        cand.start_time, cand.end_time = s_snapped, min(cand.scene.end_time, s_snapped + remaining)
                    else:
                        cand.end_time = round(cand.start_time + remaining, 3)
                    cand.role = "support" if must_include_scene_ids else "core"
                    _add_candidate(cand)

        # Step D: Chronological ordering by default
        ordered = list(chosen_map.values())
        if prefer_chronological:
            ordered.sort(key=lambda c: (c.start_time, c.scene.scene_index))

        # Step E: Fine-tune final clip to hit exact target duration when enough unused scene footage exists
        actual_total = sum(c.duration for c in ordered)
        shortfall = round(target_seconds - actual_total, 3)
        if shortfall > 0.05 and ordered:
            # Try extending eligible clips within their own scene bounds without overlapping neighbors
            for i, c in enumerate(ordered):
                if shortfall <= 0.05:
                    break
                next_start = ordered[i + 1].start_time if i + 1 < len(ordered) else c.scene.end_time
                max_end = min(c.scene.end_time, next_start)
                can_extend = max(0.0, max_end - c.end_time)
                if can_extend > 0.05:
                    add_amt = min(can_extend, shortfall)
                    ordered[i].end_time = round(c.end_time + add_amt, 3)
                    shortfall = round(shortfall - add_amt, 3)

        actual_total = round(sum(c.duration for c in ordered), 3)
        shortfall_warning: Optional[str] = None
        status = "ready"
        if actual_total < target_seconds - self.settings.duration_tolerance_seconds:
            status = "insufficient_source"
            shortfall_warning = (
                f"Source video contains {total_available:.1f}s of unique footage across "
                f"{len(scenes)} scenes, which is insufficient to reach the exact "
                f"{target_seconds}s target without duplicating clips. Generated {actual_total:.1f}s "
                f"of unique highlight footage (shortfall: {target_seconds - actual_total:.1f}s)."
            )
            logger.warning("[%s] %s", variant, shortfall_warning)

        # Persist Highlight + HighlightClips
        existing = (
            db.query(Highlight)
            .filter(Highlight.video_id == video_id, Highlight.variant == variant)
            .first()
        )
        if existing:
            db.delete(existing)
            db.flush()

        avg_score = (
            round(sum(c.score for c in ordered) / len(ordered), 2) if ordered else 0.0
        )
        hl = Highlight(
            video_id=video_id,
            variant=variant,
            target_duration_seconds=target_seconds,
            actual_duration_seconds=actual_total,
            status=status,
            shortfall_warning=shortfall_warning,
            summary_metrics={
                "clip_count": len(ordered),
                "average_score": avg_score,
                "source_duration_seconds": round(video_duration, 3),
                "unique_scene_count": len({c.scene.id for c in ordered}),
                "compression_ratio": round(actual_total / max(video_duration, 1.0), 3),
                "includes_core_scenes": len(must_include_scene_ids & {c.scene.id for c in ordered}),
            },
        )
        db.add(hl)
        db.flush()

        for order_idx, c in enumerate(ordered):
            db.add(
                HighlightClip(
                    highlight_id=hl.id,
                    scene_id=c.scene.id,
                    clip_order=order_idx,
                    start_time=c.start_time,
                    end_time=c.end_time,
                    duration=c.duration,
                    score_snapshot=round(c.score, 2),
                    role=c.role,
                    selection_reason=c.reason,
                    is_user_modified=False,
                    transition_type="fade" if order_idx > 0 else "none",
                )
            )
        db.commit()
        db.refresh(hl)
        return hl, {c.scene.id for c in ordered}

    def select_best_continuous_clip(
        self,
        db: Session,
        video_id: str,
        scenes: list[Scene],
        video_duration: float,
        target_seconds: int = 180,
        variant: str = "3m",
        skip_start_seconds: Optional[float] = None,
        skip_end_seconds: Optional[float] = None,
    ) -> Highlight:
        """Find the single highest-scoring continuous segment strictly inside main middle content."""
        if not scenes:
            raise ValueError("Cannot select best clip without analyzed scenes.")

        raw_skip_start = self.settings.skip_start_seconds if skip_start_seconds is None else max(0.0, float(skip_start_seconds))
        raw_skip_end = self.settings.skip_end_seconds if skip_end_seconds is None else max(0.0, float(skip_end_seconds))

        if video_duration > raw_skip_start + raw_skip_end + 15.0:
            effective_skip = raw_skip_start
            effective_end = video_duration - raw_skip_end
        elif video_duration > raw_skip_start + 15.0:
            effective_skip = raw_skip_start
            effective_end = video_duration
        else:
            effective_skip = 0.0
            effective_end = video_duration

        available_duration = max(0.1, effective_end - effective_skip)
        actual_target = min(float(target_seconds), available_duration)
        shortfall_warning: Optional[str] = None
        status = "ready"
        if available_duration < target_seconds - self.settings.duration_tolerance_seconds:
            status = "insufficient_source"
            shortfall_warning = (
                f"After skipping the first {effective_skip:.0f}s and last {video_duration - effective_end:.0f}s, "
                f"{available_duration:.1f}s of main content remains (shorter than the requested {target_seconds}s clip). "
                f"Returning {available_duration:.1f}s."
            )

        # Evaluate candidate windows strictly inside [effective_skip, effective_end]
        best_start = round(effective_skip, 3)
        best_end = round(min(effective_end, effective_skip + actual_target), 3)
        best_weighted_score = -1.0
        eligible = [s for s in scenes if s.end_time > effective_skip and s.start_time < effective_end] or scenes
        best_scene: Scene = eligible[0]

        if actual_target >= available_duration - 0.5:
            best_start = round(effective_skip, 3)
            best_end = round(effective_end, 3)
            best_scene = max(
                eligible,
                key=lambda s: (s.analysis.importance_score if s.analysis else 50.0),
            )
            best_weighted_score = best_scene.analysis.importance_score if best_scene.analysis else 50.0
        else:
            max_start = max(effective_skip, effective_end - actual_target)
            candidate_starts = sorted({
                round(max(effective_skip, s.start_time), 3)
                for s in eligible
                if max(effective_skip, s.start_time) + actual_target <= effective_end + 0.1
            })
            if round(max_start, 3) not in candidate_starts:
                candidate_starts.append(round(max_start, 3))
            if round(effective_skip, 3) not in candidate_starts:
                candidate_starts.insert(0, round(effective_skip, 3))

            for win_start in candidate_starts:
                win_end = min(effective_end, win_start + actual_target)
                win_dur = max(0.001, win_end - win_start)
                weighted_sum = 0.0
                top_scene_in_win: Optional[Scene] = None
                top_scene_score = -1.0
                for s in scenes:
                    ov = min(win_end, s.end_time) - max(win_start, s.start_time)
                    if ov <= 0:
                        continue
                    base = s.analysis.importance_score if s.analysis else 50.0
                    rep = s.analysis.repetition_risk if s.analysis else 0.0
                    adj = max(1.0, base - max(0.0, rep - 40.0) * 0.35)
                    weighted_sum += adj * ov
                    if adj > top_scene_score:
                        top_scene_score = adj
                        top_scene_in_win = s
                avg_score = weighted_sum / win_dur
                if avg_score > best_weighted_score:
                    best_weighted_score = avg_score
                    best_start = round(win_start, 3)
                    best_end = round(win_end, 3)
                    if top_scene_in_win is not None:
                        best_scene = top_scene_in_win

        existing = (
            db.query(Highlight)
            .filter(Highlight.video_id == video_id, Highlight.variant == variant)
            .first()
        )
        if existing:
            db.delete(existing)
            db.flush()

        clip_dur = round(max(0.1, best_end - best_start), 3)
        reason_tail = best_scene.analysis.selection_reason if best_scene.analysis else "Highest-scoring continuous segment."
        reason = (
            f"Best continuous {clip_dur:.0f}s window (avg score {best_weighted_score:.1f}/100): {reason_tail}"
        )

        hl = Highlight(
            video_id=video_id,
            variant=variant,
            target_duration_seconds=int(target_seconds),
            actual_duration_seconds=clip_dur,
            status=status,
            shortfall_warning=shortfall_warning,
            summary_metrics={
                "clip_count": 1,
                "mode": "continuous",
                "average_score": round(best_weighted_score, 2),
                "start_time": best_start,
                "end_time": best_end,
                "skipped_intro_seconds": round(effective_skip, 2),
                "skipped_outro_seconds": round(max(0.0, video_duration - effective_end), 2),
                "source_duration_seconds": round(video_duration, 3),
            },
        )
        db.add(hl)
        db.flush()

        db.add(
            HighlightClip(
                highlight_id=hl.id,
                scene_id=best_scene.id,
                clip_order=0,
                start_time=best_start,
                end_time=best_end,
                duration=clip_dur,
                score_snapshot=round(best_weighted_score, 2),
                role="best_continuous",
                selection_reason=reason,
                is_user_modified=False,
                transition_type="none",
            )
        )
        db.commit()
        db.refresh(hl)
        return hl

    @staticmethod
    def _score_candidates(
        scenes: list[Scene],
        transcripts: list[Transcript],
        video_duration: float,
        max_repetition_risk: float,
        min_start_time: float = 0.0,
        max_end_time: Optional[float] = None,
    ) -> list[SelectedClipCandidate]:
        upper_bound = video_duration if max_end_time is None else min(video_duration, max_end_time)
        candidates: list[SelectedClipCandidate] = []
        for scene in scenes:
            analysis = scene.analysis
            base_score = analysis.importance_score if analysis else 50.0
            rep_risk = analysis.repetition_risk if analysis else 0.0
            reason = analysis.selection_reason if analysis else "Selected based on visual continuity."

            # Penalize repetitive scenes while keeping them selectable if unique footage is scarce
            penalty = max(0.0, rep_risk - 35.0) * 0.45
            if rep_risk > max_repetition_risk:
                penalty += 12.0
            effective_score = max(1.0, base_score - penalty)

            clamped_start = max(min_start_time, scene.start_time)
            clamped_end = min(upper_bound, scene.end_time)
            if clamped_end - clamped_start < 1.5:
                continue

            s_t, e_t = TranscriptionService.snap_to_sentence_boundaries(
                clamped_start,
                clamped_end,
                transcripts,
                min_bound=min_start_time,
                max_bound=upper_bound,
                max_pad=1.5,
            )
            if e_t - s_t < 1.5:
                s_t, e_t = clamped_start, clamped_end

            candidates.append(
                SelectedClipCandidate(
                    scene=scene,
                    start_time=round(s_t, 3),
                    end_time=round(e_t, 3),
                    score=round(effective_score, 2),
                    role="core",
                    reason=reason,
                )
            )

        candidates.sort(key=lambda c: c.score, reverse=True)
        return candidates
