import { Routes } from '@angular/router';

export const routes: Routes = [
  { path: '', loadComponent: () => import('./features/dashboard/dashboard.component').then((m) => m.DashboardComponent) },
  { path: 'quick-clip', loadComponent: () => import('./features/quick-clip/quick-clip.component').then((m) => m.QuickClipComponent) },
  { path: 'upload', loadComponent: () => import('./features/upload/upload.component').then((m) => m.UploadComponent) },
  { path: 'videos/:id/analysis', loadComponent: () => import('./features/analysis/analysis.component').then((m) => m.AnalysisComponent) },
  { path: 'videos/:id/progress', loadComponent: () => import('./features/progress/progress.component').then((m) => m.ProgressComponent) },
  { path: 'videos/:id/scenes', loadComponent: () => import('./features/scenes/scenes.component').then((m) => m.ScenesComponent) },
  { path: 'videos/:id/highlights', loadComponent: () => import('./features/highlights/highlights.component').then((m) => m.HighlightsComponent) },
  { path: 'videos/:id/timeline', loadComponent: () => import('./features/timeline-editor/timeline-editor.component').then((m) => m.TimelineEditorComponent) },
  { path: 'videos/:id/preview', loadComponent: () => import('./features/preview/preview.component').then((m) => m.PreviewComponent) },
  { path: 'videos/:id/export', loadComponent: () => import('./features/export-settings/export-settings.component').then((m) => m.ExportSettingsComponent) },
  { path: 'downloads', loadComponent: () => import('./features/downloads/downloads.component').then((m) => m.DownloadsComponent) },
  { path: 'assets', loadComponent: () => import('./features/assets-library/assets-library.component').then((m) => m.AssetsLibraryComponent) },
  { path: '**', redirectTo: '' },
];
