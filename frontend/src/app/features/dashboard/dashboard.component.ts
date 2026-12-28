import { Component, OnInit, inject, signal } from '@angular/core';
import { CommonModule } from '@angular/common';
import { RouterLink } from '@angular/router';
import { ApiService } from '../../core/services/api.service';
import { DashboardStats, HealthInfo } from '../../core/models/api.models';
import { formatBytes, formatDuration, statusBadgeClass } from '../../core/utils/format';

@Component({
  selector: 'app-dashboard',
  standalone: true,
  imports: [CommonModule, RouterLink],
  template: `
    <div class="page-header">
      <div>
        <h1>Studio Dashboard</h1>
        <p>Automatically transform 35–40 minute videos into polished 10-minute highlights.</p>
      </div>
      <div class="row-actions">
        <a routerLink="/upload" class="btn btn-primary">+ Upload Source Video</a>
        <a routerLink="/downloads" class="btn btn-secondary">Download History</a>
      </div>
    </div>

    @if (health()) {
      <div class="card sys-bar" style="margin-bottom:20px">
        <div class="row-actions" style="justify-content:space-between;width:100%">
          <div class="row-actions">
            <span class="badge" [class]="health()!.database_ok ? 'badge-success' : 'badge-danger'">
              DB {{ health()!.database_ok ? 'Connected' : 'Error' }}
            </span>
            <span class="badge" [class]="health()!.ffmpeg.ffmpeg_available ? 'badge-success' : 'badge-danger'">
              FFmpeg {{ health()!.ffmpeg.ffmpeg_available ? 'Ready' : 'Missing' }}
            </span>
            <span class="pill">STT: {{ health()!.providers.stt }}</span>
            <span class="pill">VLM: {{ health()!.providers.vlm }}</span>
            <span class="pill">LLM: {{ health()!.providers.llm }}</span>
            <span class="pill">Runner: {{ health()!.task_runner }}</span>
          </div>
          <div class="small muted tabular">
            Limit: {{ health()!.limits.max_video_duration_minutes }} min · Target: 10m (600s)
          </div>
        </div>
      </div>
    }

    @if (stats()) {
      <div class="grid-4" style="margin-bottom:24px">
        <div class="card stat-card">
          <div class="stat-label">Total Uploaded</div>
          <div class="stat-value tabular">{{ stats()!.total_uploaded }}</div>
          <div class="small muted">{{ stats()!.total_scenes_analyzed }} scenes analyzed</div>
        </div>
        <div class="card stat-card">
          <div class="stat-label">Completed Projects</div>
          <div class="stat-value tabular" style="color:var(--success)">{{ stats()!.completed_projects }}</div>
          <div class="small muted">{{ stats()!.total_exports }} rendered exports</div>
        </div>
        <div class="card stat-card">
          <div class="stat-label">Processing Projects</div>
          <div class="stat-value tabular" style="color:var(--accent)">{{ stats()!.processing_projects }}</div>
          <div class="small muted">Active background jobs</div>
        </div>
        <div class="card stat-card">
          <div class="stat-label">Failed Projects</div>
          <div class="stat-value tabular" style="color:var(--danger)">{{ stats()!.failed_projects }}</div>
          <div class="small muted">Requires review or retry</div>
        </div>
      </div>

      <div class="card">
        <div class="row-actions" style="justify-content:space-between;margin-bottom:14px">
          <h2 style="margin:0;font-size:1.1rem">Recent Videos</h2>
          <span class="small muted">{{ stats()!.recent_videos.length }} shown</span>
        </div>

        @if (stats()!.recent_videos.length === 0) {
          <div class="empty-state">
            <h3>No videos uploaded yet</h3>
            <p>Upload your first MP4, MOV, MKV, or AVI video to start AI scene detection and highlight generation.</p>
            <a routerLink="/upload" class="btn btn-primary">Upload Your First Video</a>
          </div>
        } @else {
          <div class="table-wrap">
            <table class="data-table">
              <thead>
                <tr>
                  <th>Video</th>
                  <th>Category</th>
                  <th>Duration</th>
                  <th>Resolution</th>
                  <th>Scenes</th>
                  <th>Status</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                @for (v of stats()!.recent_videos; track v.id) {
                  <tr>
                    <td>
                      <div style="display:flex;align-items:center;gap:12px">
                        @if (v.poster_url) {
                          <img [src]="v.poster_url" class="thumb" alt="poster" />
                        } @else {
                          <div class="thumb placeholder">VID</div>
                        }
                        <div>
                          <div style="font-weight:600">{{ v.title }}</div>
                          <div class="small muted">{{ formatBytes(v.file_size_bytes) }}</div>
                        </div>
                      </div>
                    </td>
                    <td><span class="pill">{{ v.category }}</span></td>
                    <td class="tabular">{{ formatDuration(v.duration_seconds) }}</td>
                    <td class="tabular small">{{ v.width && v.height ? v.width + '×' + v.height : '—' }}</td>
                    <td class="tabular">{{ v.scene_count }}</td>
                    <td><span class="badge" [class]="statusBadgeClass(v.status)">{{ v.status }}</span></td>
                    <td>
                      <div class="row-actions">
                        <a class="btn btn-secondary btn-sm" [routerLink]="['/videos', v.id, 'analysis']">Open</a>
                        @if (v.status === 'processing' || v.status === 'rendering' || v.status === 'queued') {
                          <a class="btn btn-primary btn-sm" [routerLink]="['/videos', v.id, 'progress']">Progress</a>
                        } @else if (v.scene_count > 0) {
                          <a class="btn btn-primary btn-sm" [routerLink]="['/videos', v.id, 'highlights']">Highlights</a>
                        }
                        <button class="btn btn-danger btn-sm" (click)="remove(v.id)">Delete</button>
                      </div>
                    </td>
                  </tr>
                }
              </tbody>
            </table>
          </div>
        }
      </div>
    } @else {
      <div class="card empty-state"><p>Loading studio metrics...</p></div>
    }
  `,
  styles: [`
    .sys-bar { padding: 14px 18px; }
    .stat-label { font-size: 0.82rem; font-weight: 600; color: var(--text-secondary); }
    .stat-value { font-size: 2rem; font-weight: 800; margin: 8px 0 4px; letter-spacing: -0.02em; }
    .thumb { width: 72px; height: 42px; border-radius: 6px; object-fit: cover; border: 1px solid var(--border); flex-shrink: 0; }
    .thumb.placeholder { display: grid; place-items: center; background: var(--bg-elevated); font-size: 0.7rem; font-weight: 700; color: var(--text-muted); }
  `],
})
export class DashboardComponent implements OnInit {
  private readonly api = inject(ApiService);
  readonly stats = signal<DashboardStats | null>(null);
  readonly health = signal<HealthInfo | null>(null);
  readonly formatDuration = formatDuration;
  readonly formatBytes = formatBytes;
  readonly statusBadgeClass = statusBadgeClass;

  ngOnInit(): void {
    this.refresh();
    this.api.getHealth().subscribe({ next: (h) => this.health.set(h), error: () => {} });
  }

  refresh(): void {
    this.api.getDashboardStats().subscribe({ next: (s) => this.stats.set(s), error: () => {} });
  }

  remove(id: string): void {
    if (!confirm('Delete this video and all generated scenes/exports?')) return;
    this.api.deleteVideo(id).subscribe(() => this.refresh());
  }
}
