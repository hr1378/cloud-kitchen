import { Component, inject, signal } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { AuthService } from '../core/auth.service';

@Component({
  selector: 'app-login',
  imports: [CommonModule, FormsModule, RouterLink],
  template: `
    <div class="card">
      <h1>{{ mode() === 'login' ? 'Sign in' : 'Create account' }}</h1>

      <div class="form">
        <input type="email" [(ngModel)]="email" placeholder="Email" autocomplete="email" />
        <input type="password" [(ngModel)]="password" placeholder="Password (min 8 chars)"
               autocomplete="{{ mode() === 'login' ? 'current-password' : 'new-password' }}" />
        <button class="primary" (click)="submit()" [disabled]="busy()">
          {{ busy() ? 'Please wait…' : (mode() === 'login' ? 'Sign in' : 'Sign up') }}
        </button>
        @if (error()) { <p class="error">{{ error() }}</p> }
      </div>

      <p class="switch">
        @if (mode() === 'login') {
          No account? <a (click)="mode.set('register')">Sign up</a>
        } @else {
          Have an account? <a (click)="mode.set('login')">Sign in</a>
        }
        · <a routerLink="/">continue as guest</a>
      </p>
    </div>
  `,
  styles: [`
    .card { max-width: 400px; margin: 3rem auto; border: 1px solid #e9ecef;
      border-radius: 12px; padding: 2rem; background: #fff; }
    .form { display: flex; flex-direction: column; gap: .75rem; margin-top: 1rem; }
    input { padding: .6rem .75rem; border: 1px solid #dee2e6; border-radius: 8px; font: inherit; }
    .primary { background: #e8590c; color: #fff; border: 0; border-radius: 8px;
      padding: .7rem; font-size: 1rem; font-weight: 600; cursor: pointer; }
    .primary:disabled { opacity: .6; }
    .error { color: #c92a2a; }
    .switch { margin-top: 1rem; font-size: .9rem; }
    a { color: #e8590c; cursor: pointer; }
  `],
})
export class LoginComponent {
  private auth = inject(AuthService);
  private router = inject(Router);

  mode = signal<'login' | 'register'>('login');
  email = '';
  password = '';
  busy = signal(false);
  error = signal<string | null>(null);

  submit() {
    this.busy.set(true);
    this.error.set(null);
    const req = this.mode() === 'login'
      ? this.auth.login(this.email, this.password)
      : this.auth.register(this.email, this.password);
    req.subscribe({
      next: () => this.router.navigate(['/']),
      error: e => {
        this.error.set(e.error?.error?.message || 'Authentication failed');
        this.busy.set(false);
      },
    });
  }
}
