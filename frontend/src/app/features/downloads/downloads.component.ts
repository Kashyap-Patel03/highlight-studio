import { Component, OnInit, inject, signal } from '@angular/core';
import { CommonModule } from '@angular/common';
import { RouterLink } from '@angular/router';
import { ApiService } from '../../core/services/api.service';
import { ExportFile } from '../../core/models/api.models';
import { formatBytes, formatDuration, statusBadgeClass } from '../../core/utils/format';

@Component({
  selector: 'app-downloads',
  standalone: true,
  imports: [CommonModule, RouterLink],
  template: `
    <div class="page-header">
      <div>
        <h1>Download History</h1>
        <p>All rendered 10-minute highlight MP4 exports with integrity validation and license records.</p>
      </div>
      <a routerLink="/upload" class="btn btn-primary">+ New Project</a>
    </div>

    <div class="card">
      @if (exports().length === 0) {
        <div class="empty-state">
          <h3>No exports generated yet</h3>
          <p>Analyze a video and trigger rendering to download your highlight MP4 files.</p>
          <a routerLink="/" class="btn btn-secondary">Back to Dashboard</a>
        </div>
      } @else {
        <div class="table-wrap">
          <table class="data-table">
            <thead>
              <tr>
                <th>Export File</th>
                <th>Project</th>
                <th>Duration</th>
                <th>Spec</th>
                <th>Size</th>
                <th>Validation</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              @for (e of exports(); track e.id) {
                <tr>
                  <td><strong>{{ e.filename }}</strong></td>
                  <td><a [routerLink]="['/videos', e.video_id, 'preview']" style="color:var(--accent)">{{ e.video_title || e.video_id }}</a></td>
                  <td class="tabular">{{ formatDuration(e.actual_duration_seconds) }}</td>
                  <td class="small tabular">{{ e.width }}×{{ e.height }} · {{ e.aspect_ratio }}</td>
                  <td class="tabular">{{ formatBytes(e.file_size_bytes) }}</td>
                  <td>
                    <span class="badge" [class]="e.validation_passed ? 'badge-success' : statusBadgeClass(e.status)">
                      {{ e.validation_passed ? 'Verified' : e.status }}
                    </span>
                  </td>
                  <td>
                    <div class="row-actions">
                      @if (e.download_url) {
                        <a class="btn btn-primary btn-sm" [href]="api.mediaUrl(e.download_url)" [attr.download]="e.filename">Download</a>
                      }
                      <a class="btn btn-secondary btn-sm" [href]="api.mediaUrl('/api/exports/' + e.id + '/license-manifest')" target="_blank">License</a>
                      <button class="btn btn-danger btn-sm" (click)="removeExport(e.id)">Delete</button>
                    </div>
                  </td>
                </tr>
              }
            </tbody>
          </table>
        </div>
      }
    </div>
  `,
})
export class DownloadsComponent implements OnInit {
  readonly api = inject(ApiService);
  readonly exports = signal<ExportFile[]>([]);
  readonly formatBytes = formatBytes;
  readonly formatDuration = formatDuration;
  readonly statusBadgeClass = statusBadgeClass;

  ngOnInit(): void {
    this.load();
  }

  private load(): void {
    this.api.listExports().subscribe({ next: (list) => this.exports.set(list) });
  }

  removeExport(id: string): void {
    if (!confirm('Delete this rendered video and free all related storage?')) return;
    this.api.deleteExport(id).subscribe(() => this.load());
  }
}
