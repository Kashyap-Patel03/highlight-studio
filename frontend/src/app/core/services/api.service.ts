import { Injectable, inject } from '@angular/core';
import { HttpClient, HttpEvent } from '@angular/common/http';
import { Observable } from 'rxjs';
import {
  AudioAsset,
  DashboardStats,
  EditingSettings,
  ExportFile,
  HealthInfo,
  Highlight,
  ProcessingJob,
  SceneItem,
  TranscriptSegment,
  VideoDetail,
  VideoSummary,
} from '../models/api.models';

@Injectable({ providedIn: 'root' })
export class ApiService {
  private readonly http = inject(HttpClient);
  readonly base = ((window as any).__AIHS_API_BASE__ || '/api').replace(/\/+$/, '');
  readonly origin = this.base.startsWith('http') ? this.base.replace(/\/api$/, '') : '';

  mediaUrl(path?: string | null): string {
    if (!path) return '';
    if (path.startsWith('http://') || path.startsWith('https://')) return path;
    return `${this.origin}${path}`;
  }

  getHealth(): Observable<HealthInfo> {
    return this.http.get<HealthInfo>(`${this.base}/health`);
  }

  getDashboardStats(): Observable<DashboardStats> {
    return this.http.get<DashboardStats>(`${this.base}/dashboard/stats`);
  }

  listVideos(): Observable<{ items: VideoSummary[]; total: number }> {
    return this.http.get<{ items: VideoSummary[]; total: number }>(`${this.base}/videos`);
  }

  getVideo(id: string): Observable<VideoDetail> {
    return this.http.get<VideoDetail>(`${this.base}/videos/${id}`);
  }

  deleteVideo(id: string): Observable<void> {
    return this.http.delete<void>(`${this.base}/videos/${id}`);
  }

  uploadVideo(formData: FormData): Observable<HttpEvent<VideoDetail>> {
    return this.http.post<VideoDetail>(`${this.base}/videos/upload`, formData, {
      reportProgress: true,
      observe: 'events',
    });
  }

  importVideoFromUrl(payload: {
    url: string;
    title?: string;
    category: string;
    rights_confirmed: boolean;
    rights_note?: string;
    auto_analyze: boolean;
  }): Observable<VideoDetail> {
    return this.http.post<VideoDetail>(`${this.base}/videos/import-url`, payload);
  }

  startQuickClip(payload: {
    url: string;
    clip_duration_seconds: number;
    skip_start_seconds: number;
    skip_end_seconds: number;
    aspect_ratio: string;
    burn_captions: boolean;
    max_file_size_mb: number | null;
    hindi_banner_enabled: boolean;
    hindi_banner_line1?: string;
    hindi_banner_line2?: string;
    hindi_banner_bg_color: string;
    hindi_bottom_dialogue_enabled: boolean;
    hindi_bottom_dialogue_text?: string;
    hindi_bottom_dialogue_bg_color: string;
    title?: string;
    category: string;
    rights_confirmed: boolean;
    rights_note?: string;
  }): Observable<{ video_id: string; job_id: string; title: string; clip_duration_seconds: number; status: string; job_status_url: string }> {
    return this.http.post<{ video_id: string; job_id: string; title: string; clip_duration_seconds: number; status: string; job_status_url: string }>(
      `${this.base}/videos/quick-clip`,
      payload
    );
  }

  startAnalysis(videoId: string): Observable<ProcessingJob> {
    return this.http.post<ProcessingJob>(`${this.base}/videos/${videoId}/analyze`, {});
  }

  getJob(jobId: string): Observable<ProcessingJob> {
    return this.http.get<ProcessingJob>(`${this.base}/jobs/${jobId}`);
  }

  getVideoJobs(videoId: string): Observable<ProcessingJob[]> {
    return this.http.get<ProcessingJob[]>(`${this.base}/videos/${videoId}/jobs`);
  }

  getScenes(videoId: string): Observable<SceneItem[]> {
    return this.http.get<SceneItem[]>(`${this.base}/videos/${videoId}/scenes`);
  }

  getTranscripts(videoId: string): Observable<TranscriptSegment[]> {
    return this.http.get<TranscriptSegment[]>(`${this.base}/videos/${videoId}/transcripts`);
  }

  getHighlights(videoId: string): Observable<Highlight[]> {
    return this.http.get<Highlight[]>(`${this.base}/videos/${videoId}/highlights`);
  }

  updateHighlight(videoId: string, variant: string, clips: any[], strictDuration = false): Observable<Highlight> {
    return this.http.put<Highlight>(`${this.base}/videos/${videoId}/highlights/${variant}`, {
      clips,
      strict_duration: strictDuration,
    });
  }

  regenerateHighlight(videoId: string, variant: string, body: any = {}): Observable<Highlight> {
    return this.http.post<Highlight>(`${this.base}/videos/${videoId}/highlights/${variant}/regenerate`, body);
  }

  generateExports(videoId: string, variants: string[], editingSettings: EditingSettings): Observable<ProcessingJob> {
    return this.http.post<ProcessingJob>(`${this.base}/videos/${videoId}/generate`, {
      variants,
      editing_settings: editingSettings,
    });
  }

  listExports(videoId?: string): Observable<ExportFile[]> {
    const q = videoId ? `?video_id=${encodeURIComponent(videoId)}` : '';
    return this.http.get<ExportFile[]>(`${this.base}/exports${q}`);
  }

  getExport(exportId: string): Observable<ExportFile> {
    return this.http.get<ExportFile>(`${this.base}/exports/${exportId}`);
  }

  deleteExport(exportId: string): Observable<{ status: string; deleted_items: number; freed_bytes: number }> {
    return this.http.delete<{ status: string; deleted_items: number; freed_bytes: number }>(`${this.base}/exports/${exportId}`);
  }

  listAudioAssets(assetType?: string): Observable<AudioAsset[]> {
    const q = assetType ? `?asset_type=${assetType}` : '';
    return this.http.get<AudioAsset[]>(`${this.base}/assets/audio${q}`);
  }

  uploadAudioAsset(formData: FormData): Observable<AudioAsset> {
    return this.http.post<AudioAsset>(`${this.base}/assets/audio`, formData);
  }
}
