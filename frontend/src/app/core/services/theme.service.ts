import { Injectable, signal } from '@angular/core';

@Injectable({ providedIn: 'root' })
export class ThemeService {
  readonly theme = signal<'dark' | 'light'>(this.readInitial());

  constructor() {
    this.apply(this.theme());
  }

  toggle(): void {
    const next = this.theme() === 'dark' ? 'light' : 'dark';
    this.theme.set(next);
    this.apply(next);
    try {
      localStorage.setItem('aihs-theme', next);
    } catch {}
  }

  private readInitial(): 'dark' | 'light' {
    try {
      const saved = localStorage.getItem('aihs-theme');
      if (saved === 'light' || saved === 'dark') return saved;
    } catch {}
    return 'dark';
  }

  private apply(t: 'dark' | 'light'): void {
    document.documentElement.setAttribute('data-theme', t);
  }
}
