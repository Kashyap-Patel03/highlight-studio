import { Component, OnDestroy, inject, signal } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { ApiService } from '../../core/services/api.service';
import { ProcessingJob } from '../../core/models/api.models';
import { formatDuration } from '../../core/utils/format';

@Component({
  selector: 'app-quick-clip',
  standalone: true,
  imports: [CommonModule, FormsModule, RouterLink],
  template: `
    <div class="page-header">
      <div>
        <h1>Quick Best Clip — Direct Download</h1>
        <p>Paste an authorized video link, let AI find the single best continuous segment, and download the MP4 directly.</p>
      </div>
      <a routerLink="/upload" class="btn btn-secondary">Full Studio Upload</a>
    </div>

    <div class="card" style="max-width:860px;margin:0 auto">
      <div class="field" style="margin-bottom:14px">
        <label for="qcUrl">Video Link (YouTube or Direct HTTPS MP4)</label>
        <input
          id="qcUrl"
          type="url"
          [(ngModel)]="url"
          [disabled]="working()"
          placeholder="https://www.youtube.com/watch?v=... or https://example.com/video.mp4" />
      </div>

      <div class="grid-3" style="margin-bottom:14px">
        <div class="field">
          <label for="qcDur">Best Continuous Clip Length</label>
          <select id="qcDur" [(ngModel)]="clipDurationSeconds" [disabled]="working()">
            <option [ngValue]="600">10 Minutes (600s)</option>
          </select>
        </div>

        <div class="field">
          <label for="qcAspect">Aspect Ratio</label>
          <select id="qcAspect" [(ngModel)]="aspectRatio" [disabled]="working()">
            <option value="1:1-fit">4:4 / 1:1 Square (Full Frame + Blurred BG)</option>
            <option value="1:1">4:4 / 1:1 Square (Center Crop)</option>
            <option value="9:16-fit">9:16 Facebook / Reels (Full Frame + Blurred BG)</option>
            <option value="original">Original (preserve)</option>
            <option value="16:9">16:9 Landscape (Facebook Feed / YouTube)</option>
            <option value="9:16">9:16 Vertical (Center Crop)</option>
          </select>
        </div>

        <div class="field">
          <label for="qcCat">Category</label>
          <select id="qcCat" [(ngModel)]="category" [disabled]="working()">
            <option value="general">General</option>
            <option value="business">Business</option>
            <option value="educational">Educational</option>
            <option value="interviews">Interviews</option>
            <option value="events">Events</option>
            <option value="travel">Travel</option>
            <option value="promotional">Promotional</option>
            <option value="manufacturing">Manufacturing</option>
          </select>
        </div>
      </div>

      <div class="grid-4" style="margin-bottom:14px;align-items:center">
        <div class="field">
          <label for="qcSkipStart">Skip First (sec)</label>
          <input id="qcSkipStart" type="number" min="0" max="600" step="5" [(ngModel)]="skipStartSeconds" [disabled]="working()" />
        </div>
        <div class="field">
          <label for="qcSkipEnd">Skip Last (sec)</label>
          <input id="qcSkipEnd" type="number" min="0" max="600" step="5" [(ngModel)]="skipEndSeconds" [disabled]="working()" />
        </div>
        <div class="field">
          <label for="qcMaxSize">Max Export Size (MB)</label>
          <input id="qcMaxSize" type="number" min="10" max="2048" step="5" [(ngModel)]="maxFileSizeMb" [disabled]="working()" />
        </div>
        <label class="toggle" style="margin-top:18px;display:flex;align-items:center;gap:8px;cursor:pointer;font-size:0.9rem">
          <input type="checkbox" [(ngModel)]="burnCaptions" [disabled]="working()" style="accent-color:var(--accent);width:16px;height:16px" />
          <span><strong>English Captions</strong></span>
        </label>
      </div>

      <div class="banner-config" style="margin-bottom:14px">
        <div class="row-actions" style="justify-content:space-between;margin-bottom:10px">
          <label style="display:flex;align-items:center;gap:8px;cursor:pointer;font-size:0.9rem">
            <input type="checkbox" [(ngModel)]="hindiBannerEnabled" [disabled]="working()" style="accent-color:var(--accent);width:16px;height:16px" />
            <span><strong>Static 2-Line Hindi Banner Above Video</strong> (stays fixed, does not change)</span>
          </label>
          <input type="color" [(ngModel)]="hindiBannerBgColor" [disabled]="working() || !hindiBannerEnabled" title="Banner background color" style="width:36px;height:28px;border:none;border-radius:6px;cursor:pointer;background:transparent" />
        </div>
        @if (hindiBannerEnabled) {
          <div class="grid-2" style="margin-bottom:10px">
            <div class="field">
              <label for="qcHb1">Hindi Line 1 (optional — auto-generated after analysis)</label>
              <input id="qcHb1" type="text" maxlength="72" [(ngModel)]="hindiBannerLine1" [disabled]="working()" placeholder="e.g., इस वीडियो का सबसे खास पल!" />
            </div>
            <div class="field">
              <label for="qcHb2">Hindi Line 2 (optional — auto-generated after analysis)</label>
              <input id="qcHb2" type="text" maxlength="72" [(ngModel)]="hindiBannerLine2" [disabled]="working()" placeholder="e.g., पूरी कहानी जानने के लिए अंत तक देखें" />
            </div>
          </div>
          <div class="hindi-preview" [style.background]="hindiBannerBgColor">
            <div>{{ hindiBannerLine1 || 'इस वीडियो का सबसे खास पल!' }}</div>
            <div>{{ hindiBannerLine2 || 'पूरी कहानी जानने के लिए अंत तक देखें' }}</div>
          </div>
        }

        <hr style="border:none;border-top:1px solid var(--border);margin:12px 0" />

        <div class="row-actions" style="justify-content:space-between;margin-bottom:8px">
          <label style="display:flex;align-items:center;gap:8px;cursor:pointer;font-size:0.9rem">
            <input type="checkbox" [(ngModel)]="hindiBottomDialogueEnabled" [disabled]="working()" style="accent-color:var(--accent);width:16px;height:16px" />
            <span><strong>Bottom Dialogue Quote Bar</strong> (auto-picks 1 Hindi dialogue below video)</span>
          </label>
          <input type="color" [(ngModel)]="hindiBottomDialogueBgColor" [disabled]="working() || !hindiBottomDialogueEnabled" title="Bottom bar color" style="width:36px;height:28px;border:none;border-radius:6px;cursor:pointer;background:transparent" />
        </div>
        @if (hindiBottomDialogueEnabled) {
          <div class="field" style="margin-bottom:8px">
            <label for="qcDlg">Bottom Dialogue Line (optional — auto-picked from Hindi transcript if blank)</label>
            <input id="qcDlg" type="text" maxlength="76" [(ngModel)]="hindiBottomDialogueText" [disabled]="working()" placeholder="Auto-picked best Hindi dialogue from video transcript" />
          </div>
          <div class="dialogue-preview" [style.background]="hindiBottomDialogueBgColor">
            {{ hindiBottomDialogueText || 'वीडियो का सबसे मज़ेदार / मुख्य डायलॉग यहाँ दिखेगा' }}
          </div>
        }
      </div>

      <label class="consent-box">
        <input type="checkbox" [(ngModel)]="rightsConfirmed" [disabled]="working()" />
        <span>
          <strong>Copyright-Safe Confirmation (Required):</strong> I confirm that I own or have permission
          to download, edit, and publish this video. Original video watermarks are preserved untouched.
        </span>
      </label>

      @if (errorMsg()) {
        <div class="alert alert-danger" style="margin-top:14px">{{ errorMsg() }}</div>
      }

      <div class="row-actions" style="margin-top:18px">
        <button class="btn btn-primary" [disabled]="!canStart()" (click)="run()">
          {{ working() ? 'Analyzing & Rendering...' : 'Analyze & Get Direct Download' }}
        </button>
        @if (job()?.status === 'completed' || job()?.status === 'failed') {
          <button class="btn btn-secondary" (click)="reset()">Start Another Link</button>
        }
      </div>

      @if (job()) {
        <div class="status-box" style="margin-top:22px">
          <div class="row-actions" style="justify-content:space-between;margin-bottom:8px">
            <strong>{{ job()!.current_stage }}</strong>
            <span class="tabular" style="font-weight:800">{{ job()!.progress_percent.toFixed(0) }}%</span>
          </div>
          <div class="progress-track" style="height:12px">
            <div class="progress-fill" [style.width.%]="job()!.progress_percent"></div>
          </div>
          <p class="small muted" style="margin:8px 0 0">{{ job()!.stage_message }}</p>

          @if (job()!.error_message) {
            <div class="alert alert-danger" style="margin-top:12px">{{ job()!.error_message }}</div>
          }

          @if (job()!.status === 'completed' && job()!.stage_metrics?.['download_url']) {
            <div class="result-box" style="margin-top:18px">
              <div class="row-actions" style="justify-content:space-between;margin-bottom:10px">
                <div>
                  <span class="badge badge-success" style="margin-right:8px">Ready to Download</span>
                  <strong>{{ job()!.stage_metrics!['filename'] }}</strong>
                </div>
                <span class="small muted tabular">
                  Best Window: {{ formatDuration(job()!.stage_metrics!['clip_start_time']) }} →
                  {{ formatDuration(job()!.stage_metrics!['clip_end_time']) }}
                  ({{ formatDuration(job()!.stage_metrics!['actual_duration_seconds']) }}) ·
                  Score {{ job()!.stage_metrics!['clip_score']?.toFixed(1) }}/100
                </span>
              </div>

              @if (job()!.stage_metrics!['shortfall_warning']) {
                <div class="alert alert-warning" style="margin-bottom:10px">{{ job()!.stage_metrics!['shortfall_warning'] }}</div>
              }

              <video [src]="api.mediaUrl(job()!.stage_metrics!['stream_url'])" controls class="player"></video>

              <p class="small muted" style="margin:10px 0">{{ job()!.stage_metrics!['selection_reason'] }}</p>

              <div class="row-actions">
                <a class="btn btn-primary" [href]="api.mediaUrl(job()!.stage_metrics!['download_url'])" [attr.download]="job()!.stage_metrics!['filename']" (click)="markDownloaded()">
                  Download MP4 Now
                </a>
                <button class="btn btn-secondary" (click)="copyLink(api.mediaUrl(job()!.stage_metrics!['download_url']))">
                  {{ copied() ? 'Link Copied!' : 'Copy Direct Link' }}
                </button>
                <button class="btn btn-danger btn-sm" (click)="wipeExport()">Delete Data Now</button>
              </div>
              @if (job()!.stage_metrics!['cleaned_source_mb']) {
                <p class="small muted" style="margin:8px 0 0">
                  Auto-cleanup freed <strong>{{ job()!.stage_metrics!['cleaned_source_mb'] }} MB</strong> of source/temp files.
                  {{ downloaded() ? 'Remaining export will be wiped automatically on refresh.' : 'Click Download before refreshing.' }}
                </p>
              }

              @if (job()!.stage_metrics!['social_bio_hindi']) {
                <div class="bio-box" style="margin-top:14px">
                  <div class="row-actions" style="justify-content:space-between;margin-bottom:6px">
                    <strong class="small">Hindi Bio / Upload Caption (ready to paste)</strong>
                    <button class="btn btn-secondary btn-sm" (click)="copyBio(job()!.stage_metrics!['social_bio_hindi'])">
                      {{ bioCopied() ? 'Caption Copied!' : 'Copy Hindi Caption' }}
                    </button>
                  </div>
                  <pre class="bio-text">{{ job()!.stage_metrics!['social_bio_hindi'] }}</pre>
                </div>
              }
            </div>
          }
        </div>
      }
    </div>
  `,
  styles: [`
    .consent-box {
      display: flex; gap: 10px; align-items: flex-start; padding: 12px;
      border-radius: 10px; background: var(--bg-elevated); border: 1px solid var(--border-strong);
      font-size: 0.85rem; line-height: 1.45; cursor: pointer;
      input { margin-top: 3px; accent-color: var(--accent); }
    }
    .status-box {
      padding: 16px; border-radius: 12px; background: var(--bg-elevated); border: 1px solid var(--border);
    }
    .result-box {
      padding-top: 14px; border-top: 1px solid var(--border);
    }
    .banner-config {
      padding: 12px; border-radius: 10px; background: var(--bg-elevated); border: 1px solid var(--border);
    }
    .hindi-preview {
      border-radius: 8px; padding: 10px 14px; text-align: center;
      color: #fff; font-weight: 800; font-size: 1.02rem; line-height: 1.25;
      text-shadow: -1.5px -1.5px 0 #000, 1.5px -1.5px 0 #000, -1.5px 1.5px 0 #000, 1.5px 1.5px 0 #000;
      border-bottom: 3px solid rgba(15,23,42,0.8);
    }
    .dialogue-preview {
      border-radius: 8px; padding: 8px 14px; text-align: center;
      color: #0f172a; font-weight: 800; font-size: 0.96rem; line-height: 1.25;
      border-top: 3px solid rgba(15,23,42,0.8);
    }
    .player {
      width: 100%; max-height: 380px; border-radius: 10px; background: #000; display: block;
    }
    .bio-box {
      padding: 12px; border-radius: 10px; background: var(--bg-surface); border: 1px solid var(--border);
    }
    .bio-text {
      margin: 0; white-space: pre-wrap; font-family: inherit; font-size: 0.9rem; line-height: 1.5; color: var(--text-primary);
    }
  `],
})
export class QuickClipComponent implements OnDestroy {
  readonly api = inject(ApiService);
  readonly working = signal(false);
  readonly job = signal<ProcessingJob | null>(null);
  readonly videoId = signal<string | null>(null);
  readonly errorMsg = signal('');
  readonly copied = signal(false);
  readonly bioCopied = signal(false);
  readonly downloaded = signal(false);
  readonly formatDuration = formatDuration;
  private readonly unloadHandler = () => {
    const expId = this.job()?.stage_metrics?.['export_id'];
    if (expId && this.downloaded()) {
      try {
        fetch(`${this.api.base}/exports/${expId}`, { method: 'DELETE', keepalive: true }).catch(() => {});
      } catch {}
    }
  };

  url = '';
  clipDurationSeconds = 600;
  skipStartSeconds = 60;
  skipEndSeconds = 60;
  aspectRatio = '1:1-fit';
  burnCaptions = true;
  maxFileSizeMb = 180;
  hindiBannerEnabled = true;
  hindiBannerLine1 = '';
  hindiBannerLine2 = '';
  hindiBannerBgColor = '#B19CD9';
  hindiBottomDialogueEnabled = true;
  hindiBottomDialogueText = '';
  hindiBottomDialogueBgColor = '#F7E017';
  category = 'general';
  rightsConfirmed = false;
  private pollTimer: any;

  canStart(): boolean {
    return /^https?:\/\/.+/i.test(this.url.trim()) && this.rightsConfirmed && !this.working();
  }

  run(): void {
    if (!this.canStart()) return;
    this.errorMsg.set('');
    this.job.set(null);
    this.copied.set(false);
    this.working.set(true);

    this.api.startQuickClip({
      url: this.url.trim(),
      clip_duration_seconds: this.clipDurationSeconds,
      skip_start_seconds: Math.max(0, Number(this.skipStartSeconds) || 0),
      skip_end_seconds: Math.max(0, Number(this.skipEndSeconds) || 0),
      aspect_ratio: this.aspectRatio,
      burn_captions: this.burnCaptions,
      max_file_size_mb: this.maxFileSizeMb || 180,
      hindi_banner_enabled: this.hindiBannerEnabled,
      hindi_banner_line1: this.hindiBannerLine1.trim() || undefined,
      hindi_banner_line2: this.hindiBannerLine2.trim() || undefined,
      hindi_banner_bg_color: this.hindiBannerBgColor || '#B19CD9',
      hindi_bottom_dialogue_enabled: this.hindiBottomDialogueEnabled,
      hindi_bottom_dialogue_text: this.hindiBottomDialogueText.trim() || undefined,
      hindi_bottom_dialogue_bg_color: this.hindiBottomDialogueBgColor || '#F7E017',
      category: this.category,
      rights_confirmed: this.rightsConfirmed,
    }).subscribe({
      next: (res) => {
        this.videoId.set(res.video_id);
        this.pollJob(res.job_id);
      },
      error: (err) => {
        this.working.set(false);
        this.errorMsg.set(err?.error?.detail || 'Failed importing video from link.');
      },
    });
  }

  private pollJob(jobId: string): void {
    const fetchOnce = () => {
      this.api.getJob(jobId).subscribe({
        next: (j) => {
          this.job.set(j);
          if (j.status === 'completed' || j.status === 'failed') {
            this.working.set(false);
            if (this.pollTimer) {
              clearInterval(this.pollTimer);
              this.pollTimer = null;
            }
          }
        },
        error: () => {},
      });
    };
    fetchOnce();
    this.pollTimer = setInterval(fetchOnce, 1800);
  }

  copyLink(url: string): void {
    const full = url.startsWith('http') ? url : `${window.location.origin}${url}`;
    navigator.clipboard?.writeText(full).then(() => {
      this.copied.set(true);
      setTimeout(() => this.copied.set(false), 2500);
    }).catch(() => {});
  }

  copyBio(bio: string): void {
    navigator.clipboard?.writeText(bio).then(() => {
      this.bioCopied.set(true);
      setTimeout(() => this.bioCopied.set(false), 2500);
    }).catch(() => {});
  }

  markDownloaded(): void {
    this.downloaded.set(true);
    window.removeEventListener('beforeunload', this.unloadHandler);
    window.addEventListener('beforeunload', this.unloadHandler);
  }

  wipeExport(): void {
    const expId = this.job()?.stage_metrics?.['export_id'];
    if (!expId) {
      this.reset();
      return;
    }
    this.api.deleteExport(expId).subscribe({
      next: () => this.reset(),
      error: () => this.reset(),
    });
  }

  reset(): void {
    window.removeEventListener('beforeunload', this.unloadHandler);
    if (this.pollTimer) clearInterval(this.pollTimer);
    this.working.set(false);
    this.job.set(null);
    this.videoId.set(null);
    this.downloaded.set(false);
    this.errorMsg.set('');
    this.url = '';
  }

  ngOnDestroy(): void {
    window.removeEventListener('beforeunload', this.unloadHandler);
    if (this.pollTimer) clearInterval(this.pollTimer);
  }
}
