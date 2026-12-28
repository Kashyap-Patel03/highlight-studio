import { Component, OnInit, inject, signal } from '@angular/core';
import { CommonModule } from '@angular/common';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { ApiService } from '../../core/services/api.service';
import { SceneItem } from '../../core/models/api.models';
import { formatDuration } from '../../core/utils/format';

@Component({
  selector: 'app-scenes',
  standalone: true,
  imports: [CommonModule, RouterLink],
  template: `
    <div class="page-header">
      <div>
        <h1>Scene Gallery</h1>
        <p>Every detected scene with visual keyframes, weighted importance breakdown, repetition risk, and transcript.</p>
      </div>
      <div class="row-actions">
        <a class="btn btn-secondary" [routerLink]="['/videos', videoId, 'highlights']">Highlight Results</a>
        <button class="btn btn-secondary btn-sm" (click)="sortByScore.set(!sortByScore())">
          Sort: {{ sortByScore() ? 'Highest Score' : 'Chronological' }}
        </button>
      </div>
    </div>

    @if (sortedScenes().length === 0) {
      <div class="card empty-state">
        <h3>No scenes analyzed yet</h3>
        <p>Run AI Video Analysis to detect scenes and generate thumbnails.</p>
        <a class="btn btn-primary" [routerLink]="['/videos', videoId, 'analysis']">Go to Video Analysis</a>
      </div>
    } @else {
      <div class="grid-3">
        @for (s of sortedScenes(); track s.id) {
          <div class="card scene-card">
            <div class="thumb-wrap">
              @if (s.thumbnail_url) {
                <img [src]="s.thumbnail_url" alt="Scene thumbnail" />
              } @else {
                <div class="no-thumb">Scene {{ s.scene_index + 1 }}</div>
              }
              <span class="time-pill tabular">{{ formatDuration(s.start_time) }} – {{ formatDuration(s.end_time) }}</span>
              @if (s.analysis) {
                <span class="score-pill tabular" [class.high]="s.analysis.importance_score >= 70">
                  {{ s.analysis.importance_score.toFixed(0) }}/100
                </span>
              }
            </div>

            <div class="scene-body">
              <div class="row-actions" style="justify-content:space-between;margin-bottom:6px">
                <strong style="font-size:0.95rem">#{{ s.scene_index + 1 }} · {{ s.analysis?.main_subject || 'Scene' }}</strong>
                <span class="small muted tabular">{{ s.duration.toFixed(1) }}s</span>
              </div>

              @if (s.analysis) {
                <p class="small muted" style="margin:0 0 10px;line-height:1.45">{{ s.analysis.scene_summary }}</p>

                <div class="mini-scores">
                  <div><span>Content</span><strong class="tabular">{{ s.analysis.content_importance_score.toFixed(0) }}</strong></div>
                  <div><span>Visual</span><strong class="tabular">{{ s.analysis.visual_interest_score.toFixed(0) }}</strong></div>
                  <div><span>Speech</span><strong class="tabular">{{ s.analysis.speech_importance_score.toFixed(0) }}</strong></div>
                  <div><span>Engage</span><strong class="tabular">{{ s.analysis.engagement_score.toFixed(0) }}</strong></div>
                  <div><span>Story</span><strong class="tabular">{{ s.analysis.story_relevance_score.toFixed(0) }}</strong></div>
                  <div><span>Audio</span><strong class="tabular">{{ s.analysis.audio_quality_score.toFixed(0) }}</strong></div>
                </div>

                <div class="rep-row">
                  <span class="small muted">Repetition risk:</span>
                  <span class="badge" [class]="s.analysis.repetition_risk > 65 ? 'badge-warning' : 'badge-success'">
                    {{ s.analysis.repetition_risk.toFixed(0) }}%
                  </span>
                </div>

                <div class="reason small">{{ s.analysis.selection_reason }}</div>
              }
              @if (s.transcript_excerpt) {
                <div class="transcript small">"{{ s.transcript_excerpt }}"</div>
              }
            </div>
          </div>
        }
      </div>
    }
  `,
  styles: [`
    .scene-card { padding: 0; overflow: hidden; display: flex; flex-direction: column; }
    .thumb-wrap { position: relative; aspect-ratio: 16/9; background: #000; }
    .thumb-wrap img { width: 100%; height: 100%; object-fit: cover; display: block; }
    .no-thumb { width: 100%; height: 100%; display: grid; place-items: center; color: #94a3b8; }
    .time-pill {
      position: absolute; bottom: 8px; left: 8px; background: rgba(0,0,0,0.75);
      color: #fff; padding: 3px 8px; border-radius: 6px; font-size: 0.74rem; font-weight: 600;
    }
    .score-pill {
      position: absolute; top: 8px; right: 8px; background: rgba(15,23,42,0.88);
      color: #f8fafc; padding: 4px 9px; border-radius: 8px; font-size: 0.8rem; font-weight: 800;
      border: 1px solid rgba(255,255,255,0.18);
    }
    .score-pill.high { background: rgba(16,185,129,0.92); color: #fff; }
    .scene-body { padding: 14px; display: flex; flex-direction: column; gap: 8px; flex: 1; }
    .mini-scores { display: grid; grid-template-columns: repeat(3, 1fr); gap: 6px; }
    .mini-scores > div {
      background: var(--bg-elevated); border: 1px solid var(--border); border-radius: 7px;
      padding: 5px 8px; display: flex; justify-content: space-between; font-size: 0.75rem;
      span { color: var(--text-muted); }
    }
    .rep-row { display: flex; align-items: center; justify-content: space-between; margin-top: 2px; }
    .reason { background: var(--accent-soft); padding: 8px 10px; border-radius: 8px; color: var(--text-primary); }
    .transcript { border-left: 2px solid var(--accent-2); padding-left: 8px; color: var(--text-secondary); font-style: italic; }
  `],
})
export class ScenesComponent implements OnInit {
  private readonly route = inject(ActivatedRoute);
  private readonly api = inject(ApiService);
  videoId = '';
  readonly scenes = signal<SceneItem[]>([]);
  readonly sortByScore = signal(false);
  readonly formatDuration = formatDuration;

  ngOnInit(): void {
    this.videoId = this.route.snapshot.paramMap.get('id')!;
    this.api.getScenes(this.videoId).subscribe({ next: (s) => this.scenes.set(s), error: () => {} });
  }

  sortedScenes(): SceneItem[] {
    const list = [...this.scenes()];
    if (this.sortByScore()) {
      return list.sort((a, b) => (b.analysis?.importance_score || 0) - (a.analysis?.importance_score || 0));
    }
    return list;
  }
}
