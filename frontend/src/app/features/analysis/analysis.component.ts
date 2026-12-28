import { Component, OnInit, inject, signal } from '@angular/core';
import { CommonModule } from '@angular/common';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { ApiService } from '../../core/services/api.service';
import { VideoDetail } from '../../core/models/api.models';
import { formatBytes, formatDuration, statusBadgeClass } from '../../core/utils/format';

@Component({
  selector: 'app-analysis',
  standalone: true,
  imports: [CommonModule, RouterLink],
  template: `
    @if (video()) {
      <div class="page-header">
        <div>
          <div class="row-actions" style="margin-bottom:6px">
            <span class="badge" [class]="statusBadgeClass(video()!.status)">{{ video()!.status }}</span>
            <span class="pill">{{ video()!.category }}</span>
          </div>
          <h1>{{ video()!.title }}</h1>
          <p>{{ video()!.original_filename }}</p>
        </div>
        <div class="row-actions">
          <button class="btn btn-primary" [disabled]="starting()" (click)="runAnalysis()">
            {{ starting() ? 'Starting...' : (video()!.scene_count > 0 ? 'Re-Run Full AI Analysis' : 'Start AI Video Analysis') }}
          </button>
          <a class="btn btn-secondary" [routerLink]="['/videos', video()!.id, 'progress']">View Progress</a>
          @if (video()!.scene_count > 0) {
            <a class="btn btn-secondary" [routerLink]="['/videos', video()!.id, 'highlights']">Highlight Results</a>
          }
        </div>
      </div>

      @if (errorMsg()) {
        <div class="alert alert-danger" style="margin-bottom:16px">{{ errorMsg() }}</div>
      }

      <div class="grid-2" style="margin-bottom:20px">
        <div class="card">
          <h3 style="margin:0 0 12px">Original Source Preview</h3>
          <video [src]="video()!.stream_url" controls class="video-player"></video>
        </div>

        <div class="card">
          <h3 style="margin:0 0 14px">Technical Metadata & Pipeline Status</h3>
          <div class="kv-grid">
            <div class="kv"><span class="muted small">Duration</span><strong class="tabular">{{ formatDuration(video()!.duration_seconds) }}</strong></div>
            <div class="kv"><span class="muted small">File Size</span><strong class="tabular">{{ formatBytes(video()!.file_size_bytes) }}</strong></div>
            <div class="kv"><span class="muted small">Resolution</span><strong class="tabular">{{ video()!.width }} × {{ video()!.height }}</strong></div>
            <div class="kv"><span class="muted small">Frame Rate</span><strong class="tabular">{{ video()!.fps }} fps</strong></div>
            <div class="kv"><span class="muted small">Video Codec</span><strong>{{ video()!.video_codec || '—' }}</strong></div>
            <div class="kv"><span class="muted small">Audio Track</span><strong>{{ video()!.has_audio ? (video()!.audio_codec || 'Present') : 'None' }}</strong></div>
            <div class="kv"><span class="muted small">Detected Scenes</span><strong class="tabular">{{ video()!.scene_count }}</strong></div>
            <div class="kv"><span class="muted small">Exports Created</span><strong class="tabular">{{ video()!.export_count }}</strong></div>
          </div>

          <div class="alert alert-info" style="margin-top:16px">
            <strong>Copyright Rights Confirmed:</strong> {{ video()!.rights_note || 'User confirmed rights to edit.' }}
          </div>
        </div>
      </div>

      <div class="card">
        <h3 style="margin:0 0 12px">Quick Navigation</h3>
        <div class="row-actions">
          <a class="btn btn-secondary btn-sm" [routerLink]="['/videos', video()!.id, 'scenes']">Scene Gallery ({{ video()!.scene_count }})</a>
          <a class="btn btn-secondary btn-sm" [routerLink]="['/videos', video()!.id, 'highlights']">10m Highlights</a>
          <a class="btn btn-secondary btn-sm" [routerLink]="['/videos', video()!.id, 'timeline']">Timeline Editor</a>
          <a class="btn btn-secondary btn-sm" [routerLink]="['/videos', video()!.id, 'preview']">Video Preview</a>
          <a class="btn btn-secondary btn-sm" [routerLink]="['/videos', video()!.id, 'export']">Export Settings</a>
        </div>
      </div>
    } @else {
      <div class="card empty-state"><p>Loading video details...</p></div>
    }
  `,
  styles: [`
    .video-player { width: 100%; border-radius: 10px; background: #000; max-height: 360px; }
    .kv-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }
    .kv { background: var(--bg-elevated); border: 1px solid var(--border); border-radius: 10px; padding: 10px 12px; display: flex; flex-direction: column; gap: 3px; }
  `],
})
export class AnalysisComponent implements OnInit {
  private readonly route = inject(ActivatedRoute);
  private readonly router = inject(Router);
  private readonly api = inject(ApiService);
  readonly video = signal<VideoDetail | null>(null);
  readonly starting = signal(false);
  readonly errorMsg = signal('');
  readonly formatBytes = formatBytes;
  readonly formatDuration = formatDuration;
  readonly statusBadgeClass = statusBadgeClass;

  ngOnInit(): void {
    const id = this.route.snapshot.paramMap.get('id')!;
    this.api.getVideo(id).subscribe({
      next: (v) => this.video.set(v),
      error: (err) => this.errorMsg.set(err?.error?.detail || 'Could not load video.'),
    });
  }

  runAnalysis(): void {
    const v = this.video();
    if (!v) return;
    this.starting.set(true);
    this.errorMsg.set('');
    this.api.startAnalysis(v.id).subscribe({
      next: () => {
        this.starting.set(false);
        this.router.navigate(['/videos', v.id, 'progress']);
      },
      error: (err) => {
        this.starting.set(false);
        this.errorMsg.set(err?.error?.detail || 'Failed starting analysis.');
      },
    });
  }
}
