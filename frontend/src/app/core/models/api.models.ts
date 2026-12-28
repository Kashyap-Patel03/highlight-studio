export interface HealthInfo {
  status: string;
  app: string;
  database_ok: boolean;
  task_runner: string;
  ffmpeg: { ffmpeg_available: boolean; ffprobe_available: boolean };
  limits: {
    max_video_duration_minutes: number;
    max_upload_size_mb: number;
    short_highlight_seconds: number;
    extended_highlight_seconds: number;
  };
  providers: { stt: string; vlm: string; llm: string };
}

export interface ProcessingJob {
  id: string;
  video_id: string;
  celery_task_id?: string | null;
  job_type: 'analyze' | 'render' | string;
  status: 'queued' | 'processing' | 'completed' | 'failed' | string;
  current_stage: string;
  progress_percent: number;
  stage_message?: string | null;
  stage_metrics?: Record<string, any> | null;
  attempt_count: number;
  error_message?: string | null;
  started_at?: string | null;
  completed_at?: string | null;
  created_at: string;
}

export interface VideoSummary {
  id: string;
  title: string;
  original_filename: string;
  mime_type: string;
  file_size_bytes: number;
  duration_seconds?: number | null;
  width?: number | null;
  height?: number | null;
  fps?: number | null;
  video_codec?: string | null;
  audio_codec?: string | null;
  has_audio: boolean;
  category: string;
  status: string;
  error_message?: string | null;
  rights_confirmed: boolean;
  poster_url?: string | null;
  stream_url?: string | null;
  scene_count: number;
  created_at: string;
  updated_at: string;
}

export interface VideoDetail extends VideoSummary {
  file_hash_sha256?: string | null;
  bitrate_kbps?: number | null;
  rights_note?: string | null;
  rights_confirmed_at?: string | null;
  latest_job?: ProcessingJob | null;
  highlight_variants: string[];
  export_count: number;
}

export interface DashboardStats {
  total_uploaded: number;
  completed_projects: number;
  processing_projects: number;
  failed_projects: number;
  total_exports: number;
  total_scenes_analyzed: number;
  recent_videos: VideoSummary[];
}

export interface SceneAnalysis {
  id: string;
  scene_id: string;
  main_subject: string;
  important_action: string;
  scene_summary: string;
  speech_summary: string;
  category_tag: string;
  content_importance_score: number;
  visual_interest_score: number;
  speech_importance_score: number;
  engagement_score: number;
  story_relevance_score: number;
  audio_quality_score: number;
  importance_score: number;
  repetition_risk: number;
  selection_reason: string;
  keywords?: string[] | null;
}

export interface SceneItem {
  id: string;
  video_id: string;
  scene_index: number;
  start_time: number;
  end_time: number;
  duration: number;
  thumbnail_url?: string | null;
  avg_brightness?: number | null;
  avg_motion?: number | null;
  blur_score?: number | null;
  face_count_avg?: number | null;
  audio_energy_db?: number | null;
  silence_ratio?: number | null;
  analysis?: SceneAnalysis | null;
  transcript_excerpt: string;
}

export interface TranscriptSegment {
  id: string;
  segment_index: number;
  start_time: number;
  end_time: number;
  text: string;
  language: string;
  confidence?: number | null;
}

export interface HighlightClip {
  id: string;
  highlight_id: string;
  scene_id?: string | null;
  clip_order: number;
  start_time: number;
  end_time: number;
  duration: number;
  score_snapshot: number;
  role: string;
  selection_reason: string;
  is_user_modified: boolean;
  transition_type: string;
  caption_override?: string | null;
  thumbnail_url?: string | null;
  main_subject?: string | null;
  scene_summary?: string | null;
}

export interface Highlight {
  id: string;
  video_id: string;
  variant: '5m' | '10m' | string;
  target_duration_seconds: number;
  actual_duration_seconds: number;
  duration_delta_seconds: number;
  is_exact_duration: boolean;
  status: string;
  shortfall_warning?: string | null;
  summary_metrics?: Record<string, any> | null;
  clips: HighlightClip[];
  updated_at: string;
}

export interface EditingSettings {
  color_grading: boolean;
  color_preset: 'natural' | 'cinematic' | 'crisp' | 'warm';
  brightness: number;
  contrast: number;
  saturation: number;
  smooth_transitions: boolean;
  transition_duration: number;
  intro_card: boolean;
  intro_title?: string;
  outro_card: boolean;
  outro_text?: string;
  animated_captions: boolean;
  highlight_keywords: boolean;
  burn_subtitles: boolean;
  background_music: boolean;
  audio_asset_id?: string | null;
  music_volume: number;
  sound_effects: boolean;
  dialogue_enhancement: boolean;
  audio_normalization: boolean;
  aspect_ratio: 'original' | '16:9' | '9:16' | '9:16-fit' | '1:1' | '1:1-fit';
  resolution_height: number;
  crf: number;
  max_file_size_mb?: number | null;
  hindi_banner_enabled?: boolean;
  hindi_banner_line1?: string | null;
  hindi_banner_line2?: string | null;
  hindi_banner_bg_color?: string;
  hindi_bottom_dialogue_enabled?: boolean;
  hindi_bottom_dialogue_text?: string | null;
  hindi_bottom_dialogue_bg_color?: string;
}

export interface ExportFile {
  id: string;
  video_id: string;
  video_title?: string | null;
  variant: string;
  filename: string;
  file_size_bytes: number;
  expected_duration_seconds: number;
  actual_duration_seconds?: number | null;
  width?: number | null;
  height?: number | null;
  fps?: number | null;
  aspect_ratio: string;
  video_codec: string;
  audio_codec: string;
  license_manifest?: any;
  validation_report?: { passed?: boolean; duration_delta_seconds?: number; checks?: Array<{ name: string; passed: boolean; detail: string }> } | null;
  validation_passed: boolean;
  status: string;
  error_message?: string | null;
  stream_url?: string | null;
  download_url?: string | null;
  created_at: string;
  completed_at?: string | null;
}

export interface AudioAsset {
  id: string;
  title: string;
  asset_type: 'music' | 'sfx' | string;
  mood: string;
  artist_creator: string;
  duration_seconds: number;
  license_type: string;
  license_source: string;
  license_url?: string | null;
  attribution_text?: string | null;
  commercial_use_allowed: boolean;
  allowed_platforms?: string[] | null;
  is_builtin: boolean;
  created_at: string;
}
