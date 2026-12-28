import { Component, ElementRef, OnInit, ViewChild, inject, signal } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { ApiService } from '../../core/services/api.service';
import { Highlight, SceneItem, VideoDetail } from '../../core/models/api.models';
import { formatDuration } from '../../core/utils/format';

interface EditableClip {
  scene_id: string | null;
  start_time: number;
  end_time: number;
  role: string;
  transition_type: string;
  selection_reason: string;
  caption_override?: string | null;
}

@Component({
  selector: 'app-timeline-editor',
  standalone: true,
  imports: [CommonModule, FormsModule, RouterLink],
  template: `
    <div class="page-header">
      <div>
        <h1>Timeline Editor</h1>
        <p>Preview, trim, reorder, replace, or remove clips. Target duration is revalidated in real time.</p>
      </div>
      <div class="row-actions">
        <a class="btn btn-secondary" [routerLink]="['/videos', videoId, 'export']">Export Settings</a>
        <button class="btn btn-primary" [disabled]="saving() || editableClips.length === 0" (click)="save()">
          {{ saving() ? 'Saving...' : 'Save Timeline Changes' }}
        </button>
      </div>
    </div>

    <div class="row-actions" style="margin-bottom:14px">
      <span class="badge badge-info">10-Minute Timeline (600s)</span>
      <button class="btn btn-secondary btn-sm" (click)="regenerate()">Regenerate Automatically</button>
    </div>

    @if (feedback()) {
      <div class="alert" [class]="feedbackError() ? 'alert-danger' : 'alert-success'" style="margin-bottom:14px">{{ feedback() }}</div>
    }

    <div class="grid-2" style="margin-bottom:18px;align-items:start">
      <div class="card">
        <h3 style="margin:0 0 10px">Clip Preview Player</h3>
        @if (video()) {
          <video #player [src]="video()!.stream_url" controls style="width:100%;max-height:260px;background:#000;border-radius:10px"></video>
        }
        <p class="small muted" style="margin:10px 0 0">Click <strong>Preview</strong> on any clip below to jump straight to its source timestamp.</p>
      </div>

      <div class="card">
        <h3 style="margin:0 0 12px">Target Duration Validation</h3>
        <div class="row-actions" style="justify-content:space-between;margin-bottom:8px">
          <span class="tabular" style="font-size:1.4rem;font-weight:800">{{ formatDuration(totalDuration()) }}</span>
          <span class="small muted tabular">Target: {{ formatDuration(targetSeconds()) }} ({{ targetSeconds() }}s)</span>
        </div>
        <div class="progress-track">
          <div class="progress-fill" [style.width.%]="durationPct()"></div>
        </div>
        <div class="small" style="margin-top:10px" [style.color]="Math.abs(delta()) <= 2 ? 'var(--success)' : 'var(--warning)'">
          @if (Math.abs(delta()) <= 2) {
            Duration matches target within tolerance (±2.0s).
          } @else {
            Delta: {{ delta() > 0 ? '+' : '' }}{{ delta().toFixed(1) }}s from target {{ targetSeconds() }}s.
          }
        </div>

        <div class="row-actions" style="margin-top:16px">
          <select [(ngModel)]="addSceneId" style="flex:1;background:var(--bg-elevated);border:1px solid var(--border-strong);border-radius:8px;padding:8px">
            <option value="">+ Add scene from gallery...</option>
            @for (s of scenes(); track s.id) {
              <option [value]="s.id">#{{ s.scene_index + 1 }} ({{ formatDuration(s.start_time) }}–{{ formatDuration(s.end_time) }}) · Score {{ s.analysis?.importance_score?.toFixed(0) || '—' }}</option>
            }
          </select>
          <button class="btn btn-secondary btn-sm" [disabled]="!addSceneId" (click)="addScene()">Add</button>
        </div>
      </div>
    </div>

    <div class="card">
      <h3 style="margin:0 0 12px">Timeline Clips ({{ editableClips.length }})</h3>
      @if (editableClips.length === 0) {
        <div class="empty-state"><p>No clips in this timeline yet.</p></div>
      } @else {
        <div class="clip-editor-list">
          @for (c of editableClips; track $index; let i = $index) {
            <div class="editor-row">
              <div class="row-idx tabular">{{ i + 1 }}</div>
              <div class="row-fields">
                <div class="field-inline">
                  <label>Start (s)</label>
                  <input type="number" step="0.1" min="0" [(ngModel)]="c.start_time" />
                </div>
                <div class="field-inline">
                  <label>End (s)</label>
                  <input type="number" step="0.1" min="0.5" [(ngModel)]="c.end_time" />
                </div>
                <div class="field-inline">
                  <label>Duration</label>
                  <span class="tabular strong">{{ Math.max(0, c.end_time - c.start_time).toFixed(1) }}s</span>
                </div>
                <div class="field-inline">
                  <label>Replace Scene</label>
                  <select [(ngModel)]="c.scene_id" (change)="onReplaceScene(i, c.scene_id)">
                    @for (s of scenes(); track s.id) {
                      <option [value]="s.id">Scene #{{ s.scene_index + 1 }} ({{ s.duration.toFixed(1) }}s)</option>
                    }
                  </select>
                </div>
                <div class="field-inline">
                  <label>Transition</label>
                  <select [(ngModel)]="c.transition_type">
                    <option value="none">Cut</option>
                    <option value="fade">Fade</option>
                  </select>
                </div>
              </div>
              <div class="row-actions">
                <button class="btn btn-secondary btn-sm" (click)="previewClip(c)">Preview</button>
                <button class="btn btn-secondary btn-sm" [disabled]="i === 0" (click)="move(i, -1)">↑</button>
                <button class="btn btn-secondary btn-sm" [disabled]="i === editableClips.length - 1" (click)="move(i, 1)">↓</button>
                <button class="btn btn-danger btn-sm" (click)="removeClip(i)">Remove</button>
              </div>
            </div>
          }
        </div>
      }
    </div>
  `,
  styles: [`
    .clip-editor-list { display: flex; flex-direction: column; gap: 10px; }
    .editor-row {
      display: flex; flex-wrap: wrap; align-items: center; gap: 12px; padding: 12px;
      border-radius: 12px; background: var(--bg-elevated); border: 1px solid var(--border);
    }
    .row-idx { width: 28px; height: 28px; border-radius: 8px; background: var(--bg-surface); display: grid; place-items: center; font-weight: 700; }
    .row-fields { display: flex; flex-wrap: wrap; gap: 10px; flex: 1; align-items: center; }
    .field-inline {
      display: flex; flex-direction: column; gap: 3px;
      label { font-size: 0.72rem; color: var(--text-muted); font-weight: 600; }
      input, select {
        background: var(--bg-surface); border: 1px solid var(--border-strong);
        border-radius: 7px; padding: 6px 8px; font-size: 0.84rem; max-width: 150px;
      }
    }
    .strong { font-weight: 700; font-size: 0.88rem; }
  `],
})
export class TimelineEditorComponent implements OnInit {
  @ViewChild('player') playerRef?: ElementRef<HTMLVideoElement>;
  private readonly route = inject(ActivatedRoute);
  private readonly api = inject(ApiService);
  videoId = '';
  readonly video = signal<VideoDetail | null>(null);
  readonly scenes = signal<SceneItem[]>([]);
  readonly highlights = signal<Highlight[]>([]);
  readonly variant = signal<'10m'>('10m');
  readonly saving = signal(false);
  readonly feedback = signal('');
  readonly feedbackError = signal(false);
  editableClips: EditableClip[] = [];
  addSceneId = '';
  readonly formatDuration = formatDuration;
  readonly Math = Math;

  ngOnInit(): void {
    this.videoId = this.route.snapshot.paramMap.get('id')!;
    this.api.getVideo(this.videoId).subscribe({ next: (v) => this.video.set(v) });
    this.api.getScenes(this.videoId).subscribe({ next: (s) => this.scenes.set(s) });
    this.loadHighlights();
  }

  private loadHighlights(): void {
    this.api.getHighlights(this.videoId).subscribe({
      next: (list) => {
        this.highlights.set(list);
        this.loadEditableFromVariant(this.variant());
      },
    });
  }

  switchVariant(v: '10m'): void {
    this.variant.set(v);
    this.feedback.set('');
    this.loadEditableFromVariant(v);
  }

  private loadEditableFromVariant(v: string): void {
    const hl = this.highlights().find((h) => h.variant === v);
    this.editableClips = (hl?.clips || []).map((c) => ({
      scene_id: c.scene_id || null,
      start_time: c.start_time,
      end_time: c.end_time,
      role: c.role,
      transition_type: c.transition_type,
      selection_reason: c.selection_reason,
      caption_override: c.caption_override,
    }));
  }

  targetSeconds(): number {
    return 600;
  }

  totalDuration(): number {
    return this.editableClips.reduce((acc, c) => acc + Math.max(0, Number(c.end_time) - Number(c.start_time)), 0);
  }

  delta(): number {
    return this.totalDuration() - this.targetSeconds();
  }

  durationPct(): number {
    return Math.min(100, Math.round((this.totalDuration() / this.targetSeconds()) * 100));
  }

  move(idx: number, dir: number): void {
    const next = idx + dir;
    if (next < 0 || next >= this.editableClips.length) return;
    const copy = [...this.editableClips];
    [copy[idx], copy[next]] = [copy[next], copy[idx]];
    this.editableClips = copy;
  }

  removeClip(idx: number): void {
    this.editableClips.splice(idx, 1);
  }

  onReplaceScene(idx: number, sceneId: string | null): void {
    const sc = this.scenes().find((s) => s.id === sceneId);
    if (sc) {
      this.editableClips[idx].start_time = sc.start_time;
      this.editableClips[idx].end_time = sc.end_time;
      this.editableClips[idx].selection_reason = sc.analysis?.selection_reason || 'Manually selected scene';
    }
  }

  addScene(): void {
    const sc = this.scenes().find((s) => s.id === this.addSceneId);
    if (!sc) return;
    this.editableClips.push({
      scene_id: sc.id,
      start_time: sc.start_time,
      end_time: sc.end_time,
      role: 'support',
      transition_type: 'fade',
      selection_reason: sc.analysis?.selection_reason || 'Added manually',
    });
    this.addSceneId = '';
  }

  previewClip(c: EditableClip): void {
    const el = this.playerRef?.nativeElement;
    if (!el) return;
    el.currentTime = Math.max(0, c.start_time);
    el.play().catch(() => {});
  }

  save(): void {
    this.saving.set(true);
    this.feedback.set('');
    this.api.updateHighlight(this.videoId, this.variant(), this.editableClips, false).subscribe({
      next: (hl) => {
        this.saving.set(false);
        this.feedbackError.set(false);
        this.feedback.set(
          hl.shortfall_warning
            ? `Saved timeline (${hl.actual_duration_seconds.toFixed(1)}s). Note: ${hl.shortfall_warning}`
            : `Timeline saved cleanly (${hl.actual_duration_seconds.toFixed(1)}s).`
        );
        this.loadHighlights();
      },
      error: (err) => {
        this.saving.set(false);
        this.feedbackError.set(true);
        this.feedback.set(err?.error?.detail || 'Failed saving timeline changes.');
      },
    });
  }

  regenerate(): void {
    this.api.regenerateHighlight(this.videoId, this.variant()).subscribe(() => {
      this.feedbackError.set(false);
      this.feedback.set('Timeline regenerated automatically from analyzed scenes.');
      this.loadHighlights();
    });
  }
}
