export function formatDuration(seconds?: number | null): string {
  if (seconds == null || isNaN(seconds)) return '0:00';
  const total = Math.max(0, Math.round(seconds));
  const hrs = Math.floor(total / 3600);
  const mins = Math.floor((total % 3600) / 60);
  const secs = total % 60;
  if (hrs > 0) {
    return `${hrs}:${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}`;
  }
  return `${mins}:${String(secs).padStart(2, '0')}`;
}

export function formatBytes(bytes?: number | null): string {
  if (!bytes || bytes <= 0) return '0 B';
  const units = ['B', 'KB', 'MB', 'GB', 'TB'];
  const idx = Math.min(units.length - 1, Math.floor(Math.log(bytes) / Math.log(1024)));
  return `${(bytes / Math.pow(1024, idx)).toFixed(idx >= 2 ? 1 : 0)} ${units[idx]}`;
}

export function statusBadgeClass(status?: string | null): string {
  switch ((status || '').toLowerCase()) {
    case 'completed':
    case 'analyzed':
    case 'ready':
      return 'badge-success';
    case 'processing':
    case 'rendering':
    case 'queued':
      return 'badge-info';
    case 'failed':
      return 'badge-danger';
    case 'insufficient_source':
    case 'duration_mismatch':
    case 'completed_with_warnings':
      return 'badge-warning';
    default:
      return 'badge-neutral';
  }
}
