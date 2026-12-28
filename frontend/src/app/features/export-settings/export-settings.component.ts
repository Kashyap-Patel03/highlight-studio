import { Component, OnInit, inject, signal } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { ApiService } from '../../core/services/api.service';
import { AudioAsset, EditingSettings } from '../../core/models/api.models';

@Component({
  selector: 'app-export-settings',
  standalone: true,
  imports: [CommonModule, FormsModule, RouterLink],
  template: `
    <div class="page-header">
      <div>
        <h1>Export Settings</h1>
        <p>Customize visual grading, transitions, captions, aspect ratio, and copyright-safe audio before rendering.</p>
      </div>
      <div class="row-actions">
        <a class="btn btn-secondary" [routerLink]="['/videos', videoId, 'timeline']">Edit Timeline</a>
        <button class="btn btn-primary" [disabled]="submitting()" (click)="startRender()">
          {{ submitting() ? 'Queueing Render...' : 'Render 10-Minute Highlight Video' }}
        </button>
      </div>
    </div>

    @if (errorMsg()) {
      <div class="alert alert-danger" style="margin-bottom:16px">{{ errorMsg() }}</div>
    }

    <div class="grid-2">
      <div class="card">
        <h3 style="margin:0 0 14px">Output Files & Format</h3>

        <div class="alert alert-info" style="padding:10px 14px">
          Output: <strong>AI_Highlight_10_Minutes.mp4</strong> (600 seconds · H.264 / AAC)
        </div>

        <div class="grid-3" style="margin-top:14px">
          <div class="field">
            <label>Aspect Ratio</label>
            <select [(ngModel)]="settings.aspect_ratio">
              <option value="1:1-fit">4:4 / 1:1 Square (Full Frame + Blurred BG)</option>
              <option value="1:1">4:4 / 1:1 Square (Center Crop)</option>
              <option value="9:16-fit">9:16 Facebook / Reels (Full Frame + Blurred BG)</option>
              <option value="original">Original (preserve)</option>
              <option value="16:9">16:9 Landscape</option>
              <option value="9:16">9:16 Vertical (Center Crop)</option>
            </select>
          </div>
          <div class="field">
            <label>Target Resolution</label>
            <select [(ngModel)]="settings.resolution_height">
              <option [ngValue]="1080">1080p Full HD</option>
              <option [ngValue]="720">720p HD</option>
              <option [ngValue]="480">480p Fast Draft</option>
            </select>
          </div>
          <div class="field">
            <label>Max File Size (MB)</label>
            <input type="number" min="10" max="2048" step="5" [(ngModel)]="settings.max_file_size_mb" />
          </div>
        </div>

        <h3 style="margin:20px 0 12px">Visual Enhancements</h3>
        <label class="toggle"><input type="checkbox" [(ngModel)]="settings.color_grading" /> <span>Cinematic Color Grading & Exposure Balance</span></label>
        @if (settings.color_grading) {
          <div class="field" style="margin:8px 0 12px">
            <label>Color Preset</label>
            <select [(ngModel)]="settings.color_preset">
              <option value="natural">Natural Balanced</option>
              <option value="cinematic">Cinematic Contrast</option>
              <option value="crisp">Crisp Vibrant</option>
              <option value="warm">Warm Golden</option>
            </select>
          </div>
        }
        <label class="toggle"><input type="checkbox" [(ngModel)]="settings.smooth_transitions" /> <span>Smooth Audio/Video Fade Transitions</span></label>
        <label class="toggle"><input type="checkbox" [(ngModel)]="settings.intro_card" /> <span>Professional Opening Title Card</span></label>
        <label class="toggle"><input type="checkbox" [(ngModel)]="settings.animated_captions" /> <span>Animated English Captions (translated from speech)</span></label>
        <label class="toggle"><input type="checkbox" [(ngModel)]="settings.highlight_keywords" /> <span>Important-Word Highlighting</span></label>

        <hr style="border:none;border-top:1px solid var(--border);margin:14px 0" />

        <div class="row-actions" style="justify-content:space-between">
          <label class="toggle" style="flex:1"><input type="checkbox" [(ngModel)]="settings.hindi_banner_enabled" /> <span><strong>Static 2-Line Hindi Banner Above Video</strong></span></label>
          <input type="color" [(ngModel)]="settings.hindi_banner_bg_color" [disabled]="!settings.hindi_banner_enabled" style="width:36px;height:28px;border:none;border-radius:6px;cursor:pointer;background:transparent" />
        </div>
        @if (settings.hindi_banner_enabled) {
          <div class="grid-2" style="margin-top:8px">
            <div class="field">
              <label>Hindi Line 1 (auto if blank)</label>
              <input type="text" maxlength="72" [(ngModel)]="settings.hindi_banner_line1" placeholder="इस वीडियो का सबसे खास पल!" />
            </div>
            <div class="field">
              <label>Hindi Line 2 (auto if blank)</label>
              <input type="text" maxlength="72" [(ngModel)]="settings.hindi_banner_line2" placeholder="पूरी कहानी अंत तक देखें" />
            </div>
          </div>
          <div class="hindi-preview" [style.background]="settings.hindi_banner_bg_color || '#B19CD9'">
            <div>{{ settings.hindi_banner_line1 || 'इस वीडियो का सबसे खास पल!' }}</div>
            <div>{{ settings.hindi_banner_line2 || 'पूरी कहानी जानने के लिए अंत तक देखें' }}</div>
          </div>
        }

        <div class="row-actions" style="justify-content:space-between;margin-top:12px">
          <label class="toggle" style="flex:1"><input type="checkbox" [(ngModel)]="settings.hindi_bottom_dialogue_enabled" /> <span><strong>Bottom Dialogue Quote Bar</strong> (1 Hindi dialogue below video)</span></label>
          <input type="color" [(ngModel)]="settings.hindi_bottom_dialogue_bg_color" [disabled]="!settings.hindi_bottom_dialogue_enabled" style="width:36px;height:28px;border:none;border-radius:6px;cursor:pointer;background:transparent" />
        </div>
        @if (settings.hindi_bottom_dialogue_enabled) {
          <div class="field" style="margin-top:6px">
            <label>Dialogue Quote (auto-picked from transcript if blank)</label>
            <input type="text" maxlength="76" [(ngModel)]="settings.hindi_bottom_dialogue_text" placeholder="वीडियो का मुख्य डायलॉग..." />
          </div>
          <div class="dialogue-preview" [style.background]="settings.hindi_bottom_dialogue_bg_color || '#F7E017'">
            {{ settings.hindi_bottom_dialogue_text || 'वीडियो का सबसे मज़ेदार / मुख्य डायलॉग यहाँ दिखेगा' }}
          </div>
        }
      </div>

      <div class="card">
        <h3 style="margin:0 0 14px">Copyright-Safe Audio Settings</h3>

        <label class="toggle"><input type="checkbox" [(ngModel)]="settings.dialogue_enhancement" /> <span>Dialogue Clarity Enhancement (High-pass + Compression)</span></label>
        <label class="toggle"><input type="checkbox" [(ngModel)]="settings.audio_normalization" /> <span>Broadcast Audio Normalization (EBU R128 -16 LUFS)</span></label>

        <hr style="border:none;border-top:1px solid var(--border);margin:16px 0" />

        <label class="toggle">
          <input type="checkbox" [(ngModel)]="settings.background_music" />
          <span><strong>Include Licensed Background Music</strong> (Uncheck to export without music)</span>
        </label>

        @if (settings.background_music) {
          <div class="field" style="margin-top:10px">
            <label>Select Licensed Music Track</label>
            <select [(ngModel)]="settings.audio_asset_id">
              <option [ngValue]="null">— None / Export without music —</option>
              @for (a of musicAssets(); track a.id) {
                <option [ngValue]="a.id">{{ a.title }} · {{ a.license_type }}</option>
              }
            </select>
          </div>

          <div class="field" style="margin-top:12px">
            <label>Music Volume ({{ (settings.music_volume * 100).toFixed(0) }}%)</label>
            <input type="range" min="0.03" max="0.4" step="0.01" [(ngModel)]="settings.music_volume" />
          </div>
        }

        <div class="alert alert-info" style="margin-top:18px">
          <strong>Copyright-Safe Ledger:</strong> Every export automatically attaches a JSON License Manifest
          recording the user-attested source video hash, audio asset licenses, and allowed platforms.
          No copyright-bypass techniques are used.
          <a routerLink="/assets" style="text-decoration:underline;margin-left:4px">Manage audio library</a>
        </div>
      </div>
    </div>
  `,
  styles: [`
    .toggle {
      display: flex; align-items: center; gap: 10px; padding: 9px 10px;
      border-radius: 9px; cursor: pointer; font-size: 0.9rem;
      &:hover { background: var(--bg-elevated); }
      input { accent-color: var(--accent); width: 16px; height: 16px; }
    }
    .hindi-preview {
      margin-top: 10px; border-radius: 8px; padding: 10px 14px; text-align: center;
      color: #fff; font-weight: 800; font-size: 1rem; line-height: 1.25;
      text-shadow: -1.5px -1.5px 0 #000, 1.5px -1.5px 0 #000, -1.5px 1.5px 0 #000, 1.5px 1.5px 0 #000;
      border-bottom: 3px solid rgba(15,23,42,0.8);
    }
    .dialogue-preview {
      margin-top: 8px; border-radius: 8px; padding: 8px 14px; text-align: center;
      color: #0f172a; font-weight: 800; font-size: 0.94rem; line-height: 1.25;
      border-top: 3px solid rgba(15,23,42,0.8);
    }
  `],
})
export class ExportSettingsComponent implements OnInit {
  private readonly route = inject(ActivatedRoute);
  private readonly router = inject(Router);
  private readonly api = inject(ApiService);
  videoId = '';
  readonly submitting = signal(false);
  readonly errorMsg = signal('');
  readonly musicAssets = signal<AudioAsset[]>([]);

  settings: EditingSettings = {
    color_grading: true,
    color_preset: 'natural',
    brightness: 0.03,
    contrast: 1.06,
    saturation: 1.08,
    smooth_transitions: true,
    transition_duration: 0.45,
    intro_card: true,
    outro_card: false,
    animated_captions: true,
    highlight_keywords: true,
    burn_subtitles: true,
    background_music: false,
    audio_asset_id: null,
    music_volume: 0.14,
    sound_effects: false,
    dialogue_enhancement: true,
    audio_normalization: true,
    aspect_ratio: '1:1-fit',
    resolution_height: 1080,
    crf: 20,
    max_file_size_mb: 180,
    hindi_banner_enabled: true,
    hindi_banner_line1: '',
    hindi_banner_line2: '',
    hindi_banner_bg_color: '#B19CD9',
    hindi_bottom_dialogue_enabled: true,
    hindi_bottom_dialogue_text: '',
    hindi_bottom_dialogue_bg_color: '#F7E017',
  };

  ngOnInit(): void {
    this.videoId = this.route.snapshot.paramMap.get('id')!;
    this.api.listAudioAssets('music').subscribe({
      next: (list) => {
        this.musicAssets.set(list);
        if (list.length > 0 && !this.settings.audio_asset_id) {
          this.settings.audio_asset_id = list[0].id;
        }
      },
    });
  }

  startRender(): void {
    const variants: string[] = ['10m'];

    this.submitting.set(true);
    this.errorMsg.set('');
    this.api.generateExports(this.videoId, variants, this.settings).subscribe({
      next: () => {
        this.submitting.set(false);
        this.router.navigate(['/videos', this.videoId, 'progress']);
      },
      error: (err) => {
        this.submitting.set(false);
        this.errorMsg.set(err?.error?.detail || 'Failed queueing render job.');
      },
    });
  }
}
