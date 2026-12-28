import { Component, OnInit, inject, signal } from '@angular/core';
import { CommonModule } from '@angular/common';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { ApiService } from '../../core/services/api.service';
import { ExportFile, VideoDetail } from '../../core/models/api.models';
import { formatBytes, formatDuration, statusBadgeClass } from '../../core/utils/format';

@Component({
  selector: 'app-preview',
  standalone: true,
  imports: [CommonModule, RouterLink],
  template: `
    <div class="page-header">
      <div>
        <h1>Video Preview & Validation</h1>
        <p>Inspect your rendered 10-minute highlight video before downloading or publishing.</p>
      </div>
      <div class="row-actions">
        <a class="btn btn-secondary" [routerLink]="['/videos', videoId, 'export']">Re-Render Exports</a>
        <a class="btn btn-primary" routerLink="/downloads">All Downloads</a>
      </div>
    </div>

    @if (exports().length === 0) {
      <div class="card empty-state">
        <h3>No rendered exports yet</h3>
        <p>Go to Export Settings to render your 10-minute highlight MP4 file.</p>
        <a class="btn btn-primary" [routerLink]="['/videos', videoId, 'export']">Go to Export Settings</a>
      </div>
    } @else {
      <div class="grid-2">
        @for (e of exports(); track e.id) {
          <div class="card">
            <div class="row-actions" style="justify-content:space-between;margin-bottom:10px">
              <strong>{{ e.filename }}</strong>
              <span class="badge" [class]="statusBadgeClass(e.status)">{{ e.status }}</span>
            </div>

            @if (e.stream_url) {
              <video [src]="api.mediaUrl(e.stream_url)" controls style="width:100%;max-height:300px;background:#000;border-radius:10px"></video>
            }

            <div class="kv-row small muted tabular" style="margin-top:12px">
              <span>Duration: <strong>{{ formatDuration(e.actual_duration_seconds) }}</strong></span>
              <span>{{ e.width }}×{{ e.height }} · {{ e.aspect_ratio }}</span>
              <span>{{ formatBytes(e.file_size_bytes) }}</span>
              <span>{{ e.video_codec }}/{{ e.audio_codec }}</span>
            </div>

            @if (e.validation_report?.checks) {
              <div style="margin-top:12px;display:flex;flex-direction:column;gap:5px">
                @for (chk of e.validation_report!.checks!; track chk.name) {
                  <div class="small" [style.color]="chk.passed ? 'var(--success)' : 'var(--warning)'">
                    {{ chk.passed ? '✓' : '⚠' }} <strong>{{ chk.name }}</strong>: {{ chk.detail }}
                  </div>
                }
              </div>
            }

            @if (e.license_manifest?.social_bio_hindi) {
              <div class="bio-box" style="margin-top:12px">
                <div class="row-actions" style="justify-content:space-between;margin-bottom:6px">
                  <strong class="small">Hindi Bio / Upload Caption</strong>
                  <button class="btn btn-secondary btn-sm" (click)="copyBio(e.id, e.license_manifest.social_bio_hindi)">
                    {{ copiedId() === e.id ? 'Copied!' : 'Copy Caption' }}
                  </button>
                </div>
                <pre class="bio-text">{{ e.license_manifest.social_bio_hindi }}</pre>
              </div>
            }

            <div class="row-actions" style="margin-top:14px">
              @if (e.download_url) {
                <a class="btn btn-primary btn-sm" [href]="api.mediaUrl(e.download_url)" [attr.download]="e.filename">Download MP4</a>
              }
              <a class="btn btn-secondary btn-sm" [href]="api.mediaUrl('/api/exports/' + e.id + '/license-manifest')" target="_blank">License Manifest</a>
            </div>
          </div>
        }
      </div>
    }
  `,
  styles: [`
    .kv-row { display: flex; flex-wrap: wrap; gap: 12px; justify-content: space-between; }
    .bio-box { padding: 10px 12px; border-radius: 10px; background: var(--bg-elevated); border: 1px solid var(--border); }
    .bio-text { margin: 0; white-space: pre-wrap; font-family: inherit; font-size: 0.86rem; line-height: 1.45; }
  `],
})
export class PreviewComponent implements OnInit {
  private readonly route = inject(ActivatedRoute);
  readonly api = inject(ApiService);
  videoId = '';
  readonly video = signal<VideoDetail | null>(null);
  readonly exports = signal<ExportFile[]>([]);
  readonly copiedId = signal<string | null>(null);
  readonly formatBytes = formatBytes;
  readonly formatDuration = formatDuration;
  readonly statusBadgeClass = statusBadgeClass;

  ngOnInit(): void {
    this.videoId = this.route.snapshot.paramMap.get('id')!;
    this.api.getVideo(this.videoId).subscribe({ next: (v) => this.video.set(v) });
    this.api.listExports(this.videoId).subscribe({ next: (list) => this.exports.set(list) });
  }

  copyBio(id: string, bio: string): void {
    navigator.clipboard?.writeText(bio).then(() => {
      this.copiedId.set(id);
      setTimeout(() => this.copiedId.set(null), 2500);
    }).catch(() => {});
  }
}
