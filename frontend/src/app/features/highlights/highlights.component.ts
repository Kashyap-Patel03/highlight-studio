import { Component, OnInit, inject, signal } from '@angular/core';
import { CommonModule } from '@angular/common';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { ApiService } from '../../core/services/api.service';
import { Highlight, VideoDetail } from '../../core/models/api.models';
import { formatDuration, statusBadgeClass } from '../../core/utils/format';

@Component({
  selector: 'app-highlights',
  standalone: true,
  imports: [CommonModule, RouterLink],
  template: `
    <div class="page-header">
      <div>
        <h1>AI Highlight Results</h1>
        <p>Automatically curated 10-minute (600s) timeline ready for editing or export.</p>
      </div>
      <div class="row-actions">
        <a class="btn btn-secondary" [routerLink]="['/videos', videoId, 'timeline']">Open Timeline Editor</a>
        <a class="btn btn-primary" [routerLink]="['/videos', videoId, 'export']">Configure & Render Exports</a>
      </div>
    </div>

    @if (video()) {
      <div class="card" style="margin-bottom:20px">
        <div class="grid-2" style="align-items:center">
          <video [src]="video()!.stream_url" controls style="width:100%;max-height:260px;border-radius:10px;background:#000"></video>
          <div>
            <h2 style="margin:0 0 8px">{{ video()!.title }}</h2>
            <p class="muted small">Source duration: <strong class="tabular">{{ formatDuration(video()!.duration_seconds) }}</strong> · Category: <strong>{{ video()!.category }}</strong></p>
            <p class="muted small" style="line-height:1.5">
              The <strong>10-minute highlight cut</strong> combines the strongest hooks, key moments,
              demonstrations, and supporting scenes for complete storytelling in chronological order.
            </p>
            <div class="row-actions" style="margin-top:14px">
              <button class="btn btn-secondary btn-sm" (click)="regen('10m')">Regenerate 10-Min</button>
            </div>
          </div>
        </div>
      </div>
    }

    @if (highlights().length === 0) {
      <div class="card empty-state">
        <h3>No highlights generated yet</h3>
        <p>Run AI Video Analysis first to automatically build the 10-minute highlight timeline.</p>
        <a class="btn btn-primary" [routerLink]="['/videos', videoId, 'analysis']">Start Analysis</a>
      </div>
    } @else {
      <div class="tabs" style="margin-bottom:16px">
        @for (h of highlights(); track h.id) {
          <button class="tab active" (click)="selectedVariant.set('10m')">
            10-Minute Highlight (600s)
            <span class="pill tabular" style="margin-left:6px">{{ formatDuration(h.actual_duration_seconds) }}</span>
          </button>
        }
      </div>

      @if (activeHighlight()) {
        @if (activeHighlight()!.shortfall_warning) {
          <div class="alert alert-warning" style="margin-bottom:16px">
            <strong>Duration Notice:</strong> {{ activeHighlight()!.shortfall_warning }}
          </div>
        }

        <div class="card">
          <div class="row-actions" style="justify-content:space-between;margin-bottom:14px">
            <div class="row-actions">
              <span class="badge" [class]="statusBadgeClass(activeHighlight()!.status)">{{ activeHighlight()!.status }}</span>
              <span class="small muted tabular">{{ activeHighlight()!.clips.length }} selected clips</span>
              <span class="small muted tabular">Actual: {{ activeHighlight()!.actual_duration_seconds.toFixed(1) }}s / Target: {{ activeHighlight()!.target_duration_seconds }}s</span>
            </div>
            <a class="btn btn-secondary btn-sm" [routerLink]="['/videos', videoId, 'timeline']">Edit Timeline</a>
          </div>

          <div class="clip-list">
            @for (c of activeHighlight()!.clips; track c.id) {
              <div class="clip-item">
                <div class="clip-order tabular">{{ c.clip_order + 1 }}</div>
                @if (c.thumbnail_url) {
                  <img [src]="c.thumbnail_url" class="clip-thumb" alt="clip" />
                } @else {
                  <div class="clip-thumb ph">CLIP</div>
                }
                <div class="clip-info">
                  <div class="row-actions" style="gap:6px;margin-bottom:4px">
                    <strong>{{ c.main_subject || 'Selected Segment' }}</strong>
                    <span class="pill">{{ c.role }}</span>
                    @if (c.is_user_modified) { <span class="badge badge-info">Edited</span> }
                  </div>
                  <div class="small muted tabular">
                    Source: {{ formatDuration(c.start_time) }} → {{ formatDuration(c.end_time) }} ({{ c.duration.toFixed(1) }}s)
                  </div>
                  <div class="small" style="margin-top:4px">{{ c.selection_reason }}</div>
                </div>
                <div class="clip-score tabular">{{ c.score_snapshot.toFixed(0) }}</div>
              </div>
            }
          </div>
        </div>
      }
    }
  `,
  styles: [`
    .tabs { display: flex; flex-wrap: wrap; gap: 10px; }
    .tab {
      padding: 10px 18px; border-radius: 10px; background: var(--bg-surface);
      border: 1px solid var(--border); font-weight: 600; cursor: pointer;
    }
    .tab.active { border-color: var(--accent); background: var(--accent-soft); color: var(--accent); }
    .clip-list { display: flex; flex-direction: column; gap: 10px; }
    .clip-item {
      display: flex; align-items: center; gap: 14px; padding: 12px;
      border-radius: 12px; background: var(--bg-elevated); border: 1px solid var(--border);
    }
    .clip-order { width: 28px; height: 28px; border-radius: 8px; background: var(--bg-surface); display: grid; place-items: center; font-weight: 700; font-size: 0.85rem; }
    .clip-thumb { width: 96px; height: 54px; border-radius: 8px; object-fit: cover; flex-shrink: 0; border: 1px solid var(--border); }
    .clip-thumb.ph { display: grid; place-items: center; background: #000; color: #94a3b8; font-size: 0.72rem; }
    .clip-info { flex: 1; min-width: 0; }
    .clip-score { font-size: 1.15rem; font-weight: 800; color: var(--success); padding: 0 8px; }
  `],
})
export class HighlightsComponent implements OnInit {
  private readonly route = inject(ActivatedRoute);
  private readonly api = inject(ApiService);
  videoId = '';
  readonly video = signal<VideoDetail | null>(null);
  readonly highlights = signal<Highlight[]>([]);
  readonly selectedVariant = signal<string>('10m');
  readonly formatDuration = formatDuration;
  readonly statusBadgeClass = statusBadgeClass;

  ngOnInit(): void {
    this.videoId = this.route.snapshot.paramMap.get('id')!;
    this.api.getVideo(this.videoId).subscribe({ next: (v) => this.video.set(v) });
    this.loadHighlights();
  }

  loadHighlights(): void {
    this.api.getHighlights(this.videoId).subscribe({
      next: (list) => {
        const only10m = list.filter((h) => h.variant === '10m');
        this.highlights.set(only10m);
        this.selectedVariant.set('10m');
      },
    });
  }

  activeHighlight(): Highlight | undefined {
    return this.highlights().find((h) => h.variant === this.selectedVariant());
  }

  regen(variant: string): void {
    this.api.regenerateHighlight(this.videoId, variant).subscribe(() => this.loadHighlights());
  }
}
