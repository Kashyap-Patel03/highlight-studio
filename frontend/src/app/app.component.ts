import { Component, inject, signal } from '@angular/core';
import { CommonModule } from '@angular/common';
import { NavigationEnd, Router, RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { filter } from 'rxjs';
import { ThemeService } from './core/services/theme.service';

@Component({
  selector: 'app-root',
  standalone: true,
  imports: [CommonModule, RouterOutlet, RouterLink, RouterLinkActive],
  template: `
    <div class="app-shell">
      <aside class="sidebar" [class.open]="mobileOpen()">
        <div class="brand">
          <div class="logo">
            <svg viewBox="0 0 24 24" width="20" height="20" fill="currentColor"><path d="M8 5v14l11-7z"/></svg>
          </div>
          <div>
            <div class="brand-name">AI Highlight Studio</div>
            <div class="brand-sub">10m Highlight Engine</div>
          </div>
        </div>

        <nav class="nav">
          <div class="nav-group">Workspace</div>
          <a routerLink="/" routerLinkActive="active" [routerLinkActiveOptions]="{ exact: true }" (click)="mobileOpen.set(false)">Dashboard</a>
          <a routerLink="/quick-clip" routerLinkActive="active" (click)="mobileOpen.set(false)">Quick Best Clip</a>
          <a routerLink="/upload" routerLinkActive="active" (click)="mobileOpen.set(false)">Upload Video</a>
          <a routerLink="/downloads" routerLinkActive="active" (click)="mobileOpen.set(false)">Download History</a>
          <a routerLink="/assets" routerLinkActive="active" (click)="mobileOpen.set(false)">Audio & Licenses</a>

          @if (activeVideoId()) {
            <div class="nav-group">Active Project</div>
            <a [routerLink]="['/videos', activeVideoId(), 'analysis']" routerLinkActive="active" (click)="mobileOpen.set(false)">Video Analysis</a>
            <a [routerLink]="['/videos', activeVideoId(), 'progress']" routerLinkActive="active" (click)="mobileOpen.set(false)">Processing Progress</a>
            <a [routerLink]="['/videos', activeVideoId(), 'scenes']" routerLinkActive="active" (click)="mobileOpen.set(false)">Scene Gallery</a>
            <a [routerLink]="['/videos', activeVideoId(), 'highlights']" routerLinkActive="active" (click)="mobileOpen.set(false)">Highlight Results</a>
            <a [routerLink]="['/videos', activeVideoId(), 'timeline']" routerLinkActive="active" (click)="mobileOpen.set(false)">Timeline Editor</a>
            <a [routerLink]="['/videos', activeVideoId(), 'preview']" routerLinkActive="active" (click)="mobileOpen.set(false)">Video Preview</a>
            <a [routerLink]="['/videos', activeVideoId(), 'export']" routerLinkActive="active" (click)="mobileOpen.set(false)">Export Settings</a>
          }
        </nav>

        <div class="sidebar-footer">
          <button class="btn btn-secondary btn-sm" style="width:100%" (click)="theme.toggle()">
            {{ theme.theme() === 'dark' ? 'Switch to Light Mode' : 'Switch to Dark Mode' }}
          </button>
          <div class="small muted" style="margin-top:8px;text-align:center">Copyright-Safe Pipeline</div>
        </div>
      </aside>

      <div class="main-area">
        <header class="topbar">
          <button class="btn btn-secondary btn-sm menu-btn" (click)="mobileOpen.set(!mobileOpen())">Menu</button>
          <div class="topbar-title">AI Highlight Studio</div>
          <div class="row-actions">
            <button class="btn btn-secondary btn-sm" (click)="theme.toggle()">
              {{ theme.theme() === 'dark' ? 'Light' : 'Dark' }}
            </button>
            <a class="btn btn-primary btn-sm" routerLink="/upload">+ Upload Video</a>
          </div>
        </header>

        <main class="content">
          <router-outlet></router-outlet>
        </main>
      </div>
    </div>
  `,
  styles: [`
    .app-shell { display: flex; min-height: 100vh; }
    .sidebar {
      width: 256px;
      flex-shrink: 0;
      background: var(--bg-surface);
      border-right: 1px solid var(--border);
      display: flex;
      flex-direction: column;
      padding: 20px 14px;
      position: sticky;
      top: 0;
      height: 100vh;
      overflow-y: auto;
    }
    .brand { display: flex; align-items: center; gap: 12px; padding: 4px 8px 20px; border-bottom: 1px solid var(--border); margin-bottom: 14px; }
    .logo {
      width: 36px; height: 36px; border-radius: 10px;
      background: linear-gradient(135deg, var(--accent), var(--accent-2));
      color: #fff; display: grid; place-items: center;
    }
    .brand-name { font-weight: 700; font-size: 0.96rem; letter-spacing: -0.01em; }
    .brand-sub { font-size: 0.72rem; color: var(--text-muted); }
    .nav { display: flex; flex-direction: column; gap: 4px; flex: 1; }
    .nav-group {
      font-size: 0.7rem; font-weight: 700; text-transform: uppercase;
      letter-spacing: 0.06em; color: var(--text-muted);
      margin: 14px 10px 6px;
    }
    .nav a {
      padding: 9px 12px; border-radius: 9px; font-size: 0.89rem; font-weight: 500;
      color: var(--text-secondary); transition: all 0.14s ease;
    }
    .nav a:hover { background: var(--bg-hover); color: var(--text-primary); }
    .nav a.active { background: var(--accent-soft); color: var(--accent); font-weight: 600; }
    .sidebar-footer { padding-top: 14px; border-top: 1px solid var(--border); }
    .main-area { flex: 1; min-width: 0; display: flex; flex-direction: column; }
    .topbar {
      display: none; align-items: center; justify-content: space-between;
      padding: 12px 16px; background: var(--bg-surface); border-bottom: 1px solid var(--border);
      position: sticky; top: 0; z-index: 20;
    }
    .topbar-title { font-weight: 700; font-size: 0.95rem; }
    .content { padding: 28px 32px; max-width: 1440px; width: 100%; margin: 0 auto; }
    @media (max-width: 960px) {
      .topbar { display: flex; }
      .sidebar {
        position: fixed; left: 0; top: 0; bottom: 0; z-index: 40;
        transform: translateX(-100%); transition: transform 0.2s ease;
      }
      .sidebar.open { transform: translateX(0); box-shadow: 0 0 0 100vmax rgba(0,0,0,0.45); }
      .content { padding: 18px 16px; }
    }
  `],
})
export class AppComponent {
  readonly theme = inject(ThemeService);
  private readonly router = inject(Router);
  readonly mobileOpen = signal(false);
  readonly activeVideoId = signal<string | null>(null);

  constructor() {
    this.router.events.pipe(filter((e) => e instanceof NavigationEnd)).subscribe((e: any) => {
      const m = String(e.urlAfterRedirects || e.url).match(/\/videos\/([^/]+)/);
      if (m) this.activeVideoId.set(m[1]);
    });
  }
}
