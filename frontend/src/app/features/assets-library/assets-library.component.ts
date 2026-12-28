import { Component, OnInit, inject, signal } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { ApiService } from '../../core/services/api.service';
import { AudioAsset } from '../../core/models/api.models';
import { formatDuration } from '../../core/utils/format';

@Component({
  selector: 'app-assets-library',
  standalone: true,
  imports: [CommonModule, FormsModule],
  template: `
    <div class="page-header">
      <div>
        <h1>Copyright-Safe Audio & License Library</h1>
        <p>Manage original and properly licensed music/SFX tracks. Every export logs exact licensing metadata.</p>
      </div>
    </div>

    <div class="grid-2" style="align-items:start">
      <div class="card">
        <h3 style="margin:0 0 14px">Available Licensed Tracks ({{ assets().length }})</h3>
        <div style="display:flex;flex-direction:column;gap:12px">
          @for (a of assets(); track a.id) {
            <div class="asset-item">
              <div class="row-actions" style="justify-content:space-between;margin-bottom:4px">
                <strong>{{ a.title }}</strong>
                <span class="pill">{{ a.asset_type }}</span>
              </div>
              <div class="small muted">{{ a.artist_creator }} · {{ formatDuration(a.duration_seconds) }} · Mood: {{ a.mood }}</div>
              <div class="small" style="margin-top:4px">
                <span class="badge badge-success" style="margin-right:6px">{{ a.license_type }}</span>
                <span class="muted">Commercial: {{ a.commercial_use_allowed ? 'Yes' : 'No' }}</span>
              </div>
              <audio [src]="api.mediaUrl('/api/assets/audio/' + a.id + '/preview')" controls style="width:100%;height:34px;margin-top:8px"></audio>
            </div>
          }
        </div>
      </div>

      <div class="card">
        <h3 style="margin:0 0 14px">Add Licensed Music / SFX</h3>
        <div class="field" style="margin-bottom:10px">
          <label>Audio File (WAV/MP3/M4A/OGG/FLAC)</label>
          <input type="file" accept=".wav,.mp3,.m4a,.aac,.ogg,.flac" (change)="onFile($event)" />
        </div>
        <div class="field" style="margin-bottom:10px">
          <label>Title</label>
          <input type="text" [(ngModel)]="title" placeholder="e.g., Uplifting Corporate Theme" />
        </div>
        <div class="grid-2" style="margin-bottom:10px">
          <div class="field">
            <label>Type</label>
            <select [(ngModel)]="assetType">
              <option value="music">Music</option>
              <option value="sfx">Sound Effect</option>
            </select>
          </div>
          <div class="field">
            <label>Mood</label>
            <input type="text" [(ngModel)]="mood" placeholder="inspiring" />
          </div>
        </div>
        <div class="field" style="margin-bottom:10px">
          <label>Artist / Creator</label>
          <input type="text" [(ngModel)]="artist" placeholder="Creator or Composer Name" />
        </div>
        <div class="field" style="margin-bottom:10px">
          <label>License Type</label>
          <input type="text" [(ngModel)]="licenseType" placeholder="CC-BY-4.0 / Royalty-Free Commercial" />
        </div>
        <div class="field" style="margin-bottom:10px">
          <label>License Source / Proof</label>
          <input type="text" [(ngModel)]="licenseSource" placeholder="Invoice # or Official Library Name" />
        </div>
        <div class="field" style="margin-bottom:14px">
          <label>Attribution Text (optional)</label>
          <input type="text" [(ngModel)]="attribution" placeholder="Music by ..." />
        </div>

        <label style="display:flex;gap:8px;align-items:center;margin-bottom:14px;font-size:0.88rem">
          <input type="checkbox" [(ngModel)]="commercialAllowed" />
          <span>Commercial & multi-platform use permitted by license</span>
        </label>

        @if (msg()) {
          <div class="alert" [class]="msgError() ? 'alert-danger' : 'alert-success'" style="margin-bottom:12px">{{ msg() }}</div>
        }

        <button class="btn btn-primary" [disabled]="!file || !title || !artist || !licenseType || !licenseSource" (click)="upload()">
          Add to Licensed Library
        </button>
      </div>
    </div>
  `,
  styles: [`
    .asset-item {
      padding: 12px; border-radius: 10px; background: var(--bg-elevated); border: 1px solid var(--border);
    }
  `],
})
export class AssetsLibraryComponent implements OnInit {
  readonly api = inject(ApiService);
  readonly assets = signal<AudioAsset[]>([]);
  readonly msg = signal('');
  readonly msgError = signal(false);
  readonly formatDuration = formatDuration;

  file: File | null = null;
  title = '';
  assetType = 'music';
  mood = 'neutral';
  artist = '';
  licenseType = '';
  licenseSource = '';
  attribution = '';
  commercialAllowed = true;

  ngOnInit(): void {
    this.load();
  }

  private load(): void {
    this.api.listAudioAssets().subscribe({ next: (list) => this.assets.set(list) });
  }

  onFile(e: Event): void {
    const inp = e.target as HTMLInputElement;
    this.file = inp.files?.[0] || null;
  }

  upload(): void {
    if (!this.file) return;
    const form = new FormData();
    form.append('file', this.file);
    form.append('title', this.title);
    form.append('asset_type', this.assetType);
    form.append('mood', this.mood);
    form.append('artist_creator', this.artist);
    form.append('license_type', this.licenseType);
    form.append('license_source', this.licenseSource);
    form.append('attribution_text', this.attribution);
    form.append('commercial_use_allowed', String(this.commercialAllowed));
    this.api.uploadAudioAsset(form).subscribe({
      next: () => {
        this.msgError.set(false);
        this.msg.set('Audio asset saved with license record.');
        this.title = '';
        this.file = null;
        this.load();
      },
      error: (err) => {
        this.msgError.set(true);
        this.msg.set(err?.error?.detail || 'Failed uploading audio asset.');
      },
    });
  }
}
