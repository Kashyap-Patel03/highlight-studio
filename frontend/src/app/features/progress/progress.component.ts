import { Component, OnDestroy, OnInit, inject, signal } from '@angular/core';
import { CommonModule } from '@angular/common';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { ApiService } from '../../core/services/api.service';
import { ProcessingJob } from '../../core/models/api.models';
import { statusBadgeClass } from '../../core/utils/format';

const STAGES = [
  'Uploading',
  'Validating',
  'Scene Detection',
  'Audio Analysis',
  'Speech Transcription',
  'Visual Analysis',
  'Highlight Selection',
  'Timeline Generation',
  '10-Minute Rendering',
  'Completed',
];

@Component({
  selector: 'app-progress',
  standalone: true,
  imports: [CommonModule, RouterLink],
  template: `
    <div class="page-header">
      <div>
        <h1>Processing Progress</h1>
        <p>Live backend job telemetry — real stage percentages reported by the analysis & rendering pipeline.</p>
      </div>
      <div class="row-actions">
        <a class="btn btn-secondary" [routerLink]="['/videos', videoId, 'analysis']">Back to Project</a>
        <a class="btn btn-primary" [routerLink]="['/videos', videoId, 'highlights']">View Highlights</a>
      </div>
    </div>

    @if (latestJob()) {
      <div class="card" style="margin-bottom:20px">
        <div class="row-actions" style="justify-content:space-between;margin-bottom:10px">
          <div>
            <span class="badge" [class]="statusBadgeClass(latestJob()!.status)" style="margin-right:8px">{{ latestJob()!.status }}</span>
            <strong>{{ latestJob()!.current_stage }}</strong>
            <span class="muted small" style="margin-left:8px">({{ latestJob()!.job_type }} job)</span>
          </div>
          <div class="tabular" style="font-size:1.3rem;font-weight:800">{{ latestJob()!.progress_percent.toFixed(0) }}%</div>
        </div>

        <div class="progress-track" style="height:14px">
          <div class="progress-fill" [style.width.%]="latestJob()!.progress_percent"></div>
        </div>

        <p class="muted" style="margin:12px 0 0">{{ latestJob()!.stage_message || 'Working...' }}</p>

        @if (latestJob()!.error_message) {
          <div class="alert alert-danger" style="margin-top:14px">{{ latestJob()!.error_message }}</div>
        }
      </div>

      <div class="card">
        <h3 style="margin:0 0 14px">Pipeline Stages</h3>
        <div class="stages">
          @for (s of stages; track s; let i = $index) {
            <div class="stage-row" [class.done]="isDone(s)" [class.active]="latestJob()!.current_stage === s">
              <div class="dot">{{ isDone(s) ? '✓' : (i + 1) }}</div>
              <div class="stage-name">{{ s }}</div>
            </div>
          }
        </div>
      </div>

      @if (jobs().length > 1) {
        <div class="card" style="margin-top:20px">
          <h3 style="margin:0 0 12px">Recent Job History</h3>
          <div class="table-wrap">
            <table class="data-table">
              <thead><tr><th>Type</th><th>Stage</th><th>Progress</th><th>Status</th><th>Attempts</th></tr></thead>
              <tbody>
                @for (j of jobs(); track j.id) {
                  <tr>
                    <td><span class="pill">{{ j.job_type }}</span></td>
                    <td>{{ j.current_stage }}</td>
                    <td class="tabular">{{ j.progress_percent.toFixed(0) }}%</td>
                    <td><span class="badge" [class]="statusBadgeClass(j.status)">{{ j.status }}</span></td>
                    <td class="tabular">{{ j.attempt_count }}</td>
                  </tr>
                }
              </tbody>
            </table>
          </div>
        </div>
      }
    } @else {
      <div class="card empty-state">
        <h3>No processing jobs started yet</h3>
        <p>Start AI analysis from the Video Analysis page to track live progress here.</p>
        <a class="btn btn-primary" [routerLink]="['/videos', videoId, 'analysis']">Go to Video Analysis</a>
      </div>
    }
  `,
  styles: [`
    .stages { display: grid; grid-template-columns: repeat(auto-fill, minmax(210px, 1fr)); gap: 10px; }
    .stage-row {
      display: flex; align-items: center; gap: 10px; padding: 10px 12px;
      border-radius: 10px; border: 1px solid var(--border); background: var(--bg-elevated);
      color: var(--text-muted);
    }
    .stage-row.active { border-color: var(--accent); background: var(--accent-soft); color: var(--text-primary); font-weight: 600; }
    .stage-row.done { border-color: rgba(16,185,129,0.35); color: var(--success); }
    .dot {
      width: 24px; height: 24px; border-radius: 50%; display: grid; place-items: center;
      font-size: 0.76rem; font-weight: 700; background: var(--bg-surface); border: 1px solid var(--border);
    }
    .stage-row.done .dot { background: var(--success); color: #fff; border-color: var(--success); }
    .stage-row.active .dot { background: var(--accent); color: #fff; border-color: var(--accent); }
  `],
})
export class ProgressComponent implements OnInit, OnDestroy {
  private readonly route = inject(ActivatedRoute);
  private readonly api = inject(ApiService);
  videoId = '';
  readonly stages = STAGES;
  readonly jobs = signal<ProcessingJob[]>([]);
  readonly latestJob = signal<ProcessingJob | null>(null);
  readonly statusBadgeClass = statusBadgeClass;
  private timer: any;

  ngOnInit(): void {
    this.videoId = this.route.snapshot.paramMap.get('id')!;
    this.poll();
    this.timer = setInterval(() => this.poll(), 1800);
  }

  ngOnDestroy(): void {
    if (this.timer) clearInterval(this.timer);
  }

  private poll(): void {
    this.api.getVideoJobs(this.videoId).subscribe({
      next: (list) => {
        this.jobs.set(list);
        this.latestJob.set(list[0] || null);
        if (list[0] && ['completed', 'failed'].includes(list[0].status) && this.timer) {
          clearInterval(this.timer);
          this.timer = null;
        }
      },
      error: () => {},
    });
  }

  isDone(stage: string): boolean {
    const job = this.latestJob();
    if (!job) return false;
    if (job.status === 'completed' && stage !== '10-Minute Rendering' && job.job_type === 'analyze') {
      return true;
    }
    if (job.status === 'completed') return true;
    const currIdx = STAGES.indexOf(job.current_stage);
    const idx = STAGES.indexOf(stage);
    return idx >= 0 && currIdx > idx;
  }
}
