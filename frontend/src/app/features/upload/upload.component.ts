import { Component, inject, signal } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { HttpEventType } from '@angular/common/http';
import { Router } from '@angular/router';
import { ApiService } from '../../core/services/api.service';
import { VideoDetail } from '../../core/models/api.models';
import { formatBytes, formatDuration } from '../../core/utils/format';

@Component({
  selector: 'app-upload',
  standalone: true,
  imports: [CommonModule, FormsModule],
  template: `
    <div class="page-header">
      <div>
        <h1>Add Source Video</h1>
        <p>Upload a video file or paste an authorized YouTube / direct HTTPS video link for one-click AI analysis.</p>
      </div>
    </div>

    <div class="mode-tabs" style="margin-bottom:18px">
      <button class="mode-tab" [class.active]="mode() === 'file'" (click)="switchMode('file')">
        Upload Video File
      </button>
      <button class="mode-tab" [class.active]="mode() === 'url'" (click)="switchMode('url')">
        Import from Link (YouTube / Direct URL)
      </button>
    </div>

    <div class="grid-2">
      <div class="card">
        @if (mode() === 'file') {
          <div
            class="dropzone"
            [class.dragging]="dragging()"
            (dragover)="onDragOver($event)"
            (dragleave)="dragging.set(false)"
            (drop)="onDrop($event)"
            (click)="fileInput.click()">
            <input #fileInput type="file" accept=".mp4,.mov,.mkv,.avi,video/*" hidden (change)="onFileSelected($event)" />
            <div class="dz-icon">↑</div>
            <h3>{{ selectedFile() ? selectedFile()!.name : 'Drag & drop your video here' }}</h3>
            <p class="muted small">
              {{ selectedFile() ? formatBytes(selectedFile()!.size) : 'or click to browse MP4, MOV, MKV, AVI (max 40 min)' }}
            </p>
          </div>

          @if (selectedFile()) {
            <div class="meta-grid" style="margin-top:16px">
              <div class="meta-item"><span class="muted small">Filename</span><strong>{{ selectedFile()!.name }}</strong></div>
              <div class="meta-item"><span class="muted small">File Size</span><strong class="tabular">{{ formatBytes(selectedFile()!.size) }}</strong></div>
              <div class="meta-item"><span class="muted small">Format</span><strong>{{ selectedFile()!.type || 'video/*' }}</strong></div>
              <div class="meta-item"><span class="muted small">Duration (local probe)</span><strong class="tabular">{{ localDuration() ? formatDuration(localDuration()) : 'Verified on upload' }}</strong></div>
            </div>
          }

          @if (uploading()) {
            <div style="margin-top:18px">
              <div class="row-actions" style="justify-content:space-between;margin-bottom:6px">
                <span class="small">Uploading & validating video...</span>
                <span class="small tabular"><strong>{{ uploadPercent() }}%</strong></span>
              </div>
              <div class="progress-track">
                <div class="progress-fill" [style.width.%]="uploadPercent()"></div>
              </div>
            </div>
          }
        } @else {
          <div class="url-panel">
            <div class="dz-icon">⟶</div>
            <h3 style="margin:12px 0 6px">Paste Video Link</h3>
            <p class="muted small" style="margin:0 0 18px">
              Supports authorized <strong>YouTube</strong> links and direct <strong>HTTPS .mp4/.mov/.mkv/.avi</strong> URLs.
              Downloads up to 1080p MP4 automatically (max 40 min) and starts AI analysis right away.
            </p>

            <div class="field" style="text-align:left">
              <label for="videoUrl">Video URL</label>
              <input
                id="videoUrl"
                type="url"
                [(ngModel)]="videoUrl"
                placeholder="https://www.youtube.com/watch?v=... or https://example.com/video.mp4" />
            </div>

            <div class="url-tips small muted">
              <div>• Duration is checked before downloading to save time.</div>
              <div>• Private, age-gated, or live streams cannot be imported — upload from YouTube Studio instead.</div>
            </div>

            @if (importing()) {
              <div class="alert alert-info" style="margin-top:14px;text-align:left">
                Importing video from link, validating with FFmpeg, and preparing AI analysis... Please wait.
              </div>
            }
          </div>
        }

        @if (errorMsg()) {
          <div class="alert alert-danger" style="margin-top:14px">{{ errorMsg() }}</div>
        }
      </div>

      <div class="card">
        <h2 style="margin:0 0 16px;font-size:1.1rem">Project Details & Rights Confirmation</h2>

        <div class="field" style="margin-bottom:14px">
          <label for="title">Project Title <span class="muted small">(auto-filled if blank)</span></label>
          <input id="title" type="text" [(ngModel)]="title" placeholder="e.g., Factory Tour Q4 2026" />
        </div>

        <div class="field" style="margin-bottom:14px">
          <label for="category">Video Category</label>
          <select id="category" [(ngModel)]="category">
            <option value="general">General Entertainment</option>
            <option value="business">Business</option>
            <option value="manufacturing">Manufacturing & Engineering</option>
            <option value="factory_tour">Factory Tour</option>
            <option value="events">Events & Celebrations</option>
            <option value="travel">Travel</option>
            <option value="educational">Educational</option>
            <option value="interviews">Interviews & Conversations</option>
            <option value="personal">Personal</option>
            <option value="promotional">Promotional</option>
          </select>
        </div>

        <div class="field" style="margin-bottom:14px">
          <label for="rightsNote">Ownership / Permission Note (optional)</label>
          <input id="rightsNote" type="text" [(ngModel)]="rightsNote" placeholder="e.g., Our own YouTube channel video" />
        </div>

        <label class="consent-box">
          <input type="checkbox" [(ngModel)]="rightsConfirmed" />
          <span>
            <strong>Copyright-Safe Confirmation (Required):</strong> I confirm that I own or have explicit
            permission to download, edit, and publish this video content.
          </span>
        </label>

        @if (mode() === 'file') {
          <div class="row-actions" style="margin-top:20px">
            <button class="btn btn-primary" [disabled]="!canSubmitFile()" (click)="submitFile(true)">
              {{ uploading() ? 'Uploading...' : 'Upload & Start AI Analysis' }}
            </button>
            <button class="btn btn-secondary" [disabled]="!canSubmitFile()" (click)="submitFile(false)">
              Upload Only
            </button>
          </div>
        } @else {
          <div class="row-actions" style="margin-top:20px">
            <button class="btn btn-primary" [disabled]="!canSubmitUrl()" (click)="submitUrl(true)">
              {{ importing() ? 'Importing...' : 'Import & Start AI Analysis' }}
            </button>
            <button class="btn btn-secondary" [disabled]="!canSubmitUrl()" (click)="submitUrl(false)">
              Import Only
            </button>
          </div>
        }

        @if (uploadedVideo()) {
          <div class="alert alert-success" style="margin-top:16px">
            Ready: <strong>{{ uploadedVideo()!.title }}</strong> —
            {{ formatDuration(uploadedVideo()!.duration_seconds) }},
            {{ uploadedVideo()!.width }}×{{ uploadedVideo()!.height }} &#64; {{ uploadedVideo()!.fps }} fps.
          </div>
        }
      </div>
    </div>
  `,
  styles: [`
    .mode-tabs { display: flex; flex-wrap: wrap; gap: 10px; }
    .mode-tab {
      padding: 10px 18px;
      border-radius: 10px;
      border: 1px solid var(--border);
      background: var(--bg-surface);
      font-weight: 600;
      font-size: 0.9rem;
      cursor: pointer;
      color: var(--text-secondary);
      transition: all 0.14s ease;

      &.active {
        border-color: var(--accent);
        background: var(--accent-soft);
        color: var(--accent);
      }
    }
    .dropzone {
      border: 2px dashed var(--border-strong);
      border-radius: 14px;
      padding: 48px 24px;
      text-align: center;
      cursor: pointer;
      transition: all 0.16s ease;
      background: var(--bg-elevated);

      &:hover, &.dragging {
        border-color: var(--accent);
        background: var(--accent-soft);
      }
      h3 { margin: 12px 0 6px; font-size: 1.05rem; word-break: break-word; }
      p { margin: 0; }
    }
    .url-panel {
      border: 1px solid var(--border-strong);
      border-radius: 14px;
      padding: 32px 24px;
      text-align: center;
      background: var(--bg-elevated);
    }
    .url-tips {
      margin-top: 14px;
      text-align: left;
      display: flex;
      flex-direction: column;
      gap: 4px;
    }
    .dz-icon {
      width: 48px; height: 48px; border-radius: 12px; margin: 0 auto;
      background: var(--accent-soft); color: var(--accent);
      display: grid; place-items: center; font-size: 1.5rem; font-weight: 700;
    }
    .meta-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }
    .meta-item {
      background: var(--bg-elevated); border: 1px solid var(--border); border-radius: 10px;
      padding: 10px 12px; display: flex; flex-direction: column; gap: 3px; word-break: break-word;
    }
    .consent-box {
      display: flex; gap: 10px; align-items: flex-start; padding: 12px;
      border-radius: 10px; background: var(--bg-elevated); border: 1px solid var(--border-strong);
      font-size: 0.85rem; line-height: 1.45; cursor: pointer;
      input { margin-top: 3px; accent-color: var(--accent); }
    }
  `],
})
export class UploadComponent {
  private readonly api = inject(ApiService);
  private readonly router = inject(Router);

  readonly mode = signal<'file' | 'url'>('file');
  readonly selectedFile = signal<File | null>(null);
  readonly localDuration = signal<number | null>(null);
  readonly dragging = signal(false);
  readonly uploading = signal(false);
  readonly importing = signal(false);
  readonly uploadPercent = signal(0);
  readonly errorMsg = signal('');
  readonly uploadedVideo = signal<VideoDetail | null>(null);

  videoUrl = '';
  title = '';
  category = 'general';
  rightsNote = '';
  rightsConfirmed = false;

  readonly formatBytes = formatBytes;
  readonly formatDuration = formatDuration;

  switchMode(next: 'file' | 'url'): void {
    this.mode.set(next);
    this.errorMsg.set('');
  }

  canSubmitFile(): boolean {
    return !!this.selectedFile() && this.rightsConfirmed && !this.uploading();
  }

  canSubmitUrl(): boolean {
    const clean = this.videoUrl.trim();
    return /^https?:\/\/.+/i.test(clean) && this.rightsConfirmed && !this.importing();
  }

  onDragOver(e: DragEvent): void {
    e.preventDefault();
    this.dragging.set(true);
  }

  onDrop(e: DragEvent): void {
    e.preventDefault();
    this.dragging.set(false);
    const f = e.dataTransfer?.files?.[0];
    if (f) this.pickFile(f);
  }

  onFileSelected(e: Event): void {
    const input = e.target as HTMLInputElement;
    const f = input.files?.[0];
    if (f) this.pickFile(f);
  }

  private pickFile(file: File): void {
    this.errorMsg.set('');
    this.uploadedVideo.set(null);
    const ext = '.' + (file.name.split('.').pop() || '').toLowerCase();
    if (!['.mp4', '.mov', '.mkv', '.avi'].includes(ext)) {
      this.errorMsg.set(`Unsupported format '${ext}'. Choose MP4, MOV, MKV, or AVI.`);
      return;
    }
    this.selectedFile.set(file);
    if (!this.title) {
      this.title = file.name.replace(/\.[^.]+$/, '').replace(/[_-]+/g, ' ');
    }
    this.probeLocalDuration(file);
  }

  private probeLocalDuration(file: File): void {
    try {
      const url = URL.createObjectURL(file);
      const vid = document.createElement('video');
      vid.preload = 'metadata';
      vid.onloadedmetadata = () => {
        URL.revokeObjectURL(url);
        if (isFinite(vid.duration)) this.localDuration.set(vid.duration);
      };
      vid.onerror = () => URL.revokeObjectURL(url);
      vid.src = url;
    } catch {}
  }

  submitFile(autoAnalyze = true): void {
    const file = this.selectedFile();
    if (!file || !this.rightsConfirmed) return;

    this.errorMsg.set('');
    this.uploading.set(true);
    this.uploadPercent.set(0);

    const form = new FormData();
    form.append('file', file);
    if (this.title.trim()) form.append('title', this.title.trim());
    form.append('category', this.category);
    form.append('rights_confirmed', String(this.rightsConfirmed));
    if (this.rightsNote.trim()) form.append('rights_note', this.rightsNote.trim());

    this.api.uploadVideo(form).subscribe({
      next: (ev) => {
        if (ev.type === HttpEventType.UploadProgress && ev.total) {
          this.uploadPercent.set(Math.round((ev.loaded / ev.total) * 100));
        } else if (ev.type === HttpEventType.Response && ev.body) {
          this.uploading.set(false);
          this.uploadPercent.set(100);
          this.uploadedVideo.set(ev.body);
          if (autoAnalyze) {
            this.api.startAnalysis(ev.body.id).subscribe({
              next: () => this.router.navigate(['/videos', ev.body!.id, 'progress']),
              error: (err) => this.errorMsg.set(err?.error?.detail || 'Failed starting analysis.'),
            });
          } else {
            this.router.navigate(['/videos', ev.body.id, 'analysis']);
          }
        }
      },
      error: (err) => {
        this.uploading.set(false);
        this.errorMsg.set(err?.error?.detail || 'Upload failed. Check file format, size, and rights confirmation.');
      },
    });
  }

  submitUrl(autoAnalyze = true): void {
    if (!this.canSubmitUrl()) return;

    this.errorMsg.set('');
    this.importing.set(true);
    this.uploadedVideo.set(null);

    this.api.importVideoFromUrl({
      url: this.videoUrl.trim(),
      title: this.title.trim() || undefined,
      category: this.category,
      rights_confirmed: this.rightsConfirmed,
      rights_note: this.rightsNote.trim() || undefined,
      auto_analyze: autoAnalyze,
    }).subscribe({
      next: (video) => {
        this.importing.set(false);
        this.uploadedVideo.set(video);
        if (autoAnalyze) {
          this.router.navigate(['/videos', video.id, 'progress']);
        } else {
          this.router.navigate(['/videos', video.id, 'analysis']);
        }
      },
      error: (err) => {
        this.importing.set(false);
        this.errorMsg.set(err?.error?.detail || 'Failed to import video from link.');
      },
    });
  }
}
