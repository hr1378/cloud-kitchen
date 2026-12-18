import { Component, inject, signal } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { Router, RouterLink, ActivatedRoute } from '@angular/router';
import { AuthService, AuthUser } from '../core/auth.service';

type Portal = 'customer' | 'employee' | 'partner';

const DEMO_ACCOUNTS: Record<Portal, { label: string; email: string; password: string }[]> = {
  customer: [
    { label: 'Customer', email: 'customer@cloudkitchen.dev', password: 'customer12345' },
    { label: 'Ana (history)', email: 'ana@cloudkitchen.dev', password: 'ana12345' },
  ],
  employee: [
    { label: 'Kitchen owner', email: 'kitchen@cloudkitchen.dev', password: 'kitchen12345' },
    { label: 'Chef — Tokyo', email: 'chef.tokyo@cloudkitchen.dev', password: 'chef12345' },
    { label: 'Staff — Nonna\'s', email: 'staff.nonnas@cloudkitchen.dev', password: 'nonnas12345' },
    { label: 'Admin', email: 'admin@cloudkitchen.dev', password: 'admin12345' },
  ],
  partner: [
    { label: 'Delivery partner', email: 'partner@cloudkitchen.dev', password: 'partner12345' },
  ],
};

const PORTAL_LABELS: Record<Portal, string> = {
  customer: 'Customer',
  employee: 'Employee',
  partner: 'Delivery partner',
};

@Component({
  selector: 'app-login',
  imports: [CommonModule, FormsModule, RouterLink],
  template: `
    <div class="card">
      <h1>Sign in</h1>

      <div class="tabs">
        @for (p of portals; track p) {
          <button class="tab" [class.active]="portal() === p" (click)="portal.set(p)">
            {{ portalLabels[p] }}
          </button>
        }
      </div>

      @if (portal() === 'customer' && mode() === 'register') {
        <div class="form">
          <input type="email" [(ngModel)]="email" placeholder="Email" autocomplete="email" />
          <input type="password" [(ngModel)]="password" placeholder="Password (min 8 chars)"
                 autocomplete="new-password" />
          <button class="primary" (click)="submit()" [disabled]="busy()">
            {{ busy() ? 'Please wait…' : 'Create account' }}
          </button>
          @if (error()) { <p class="error">{{ error() }}</p> }
        </div>
        <p class="switch">Have an account? <a (click)="mode.set('login')">Sign in</a>
          · <a routerLink="/">continue as guest</a></p>
      } @else {
        <div class="form">
          <input type="email" [(ngModel)]="email" placeholder="Email" autocomplete="email" />
          <input type="password" [(ngModel)]="password" placeholder="Password"
                 autocomplete="current-password" (keyup.enter)="submit()" />
          <button class="primary" (click)="submit()" [disabled]="busy()">
            {{ busy() ? 'Please wait…' : 'Sign in as ' + portalLabels[portal()] }}
          </button>
          @if (error()) { <p class="error">{{ error() }}</p> }
        </div>

        <div class="demo">
          <h3>Demo accounts</h3>
          <div class="demo-grid">
            @for (d of demoAccounts[portal()]; track d.email) {
              <button class="demo-btn" (click)="quickSignIn(d.email, d.password)" [disabled]="busy()">
                {{ d.label }}
              </button>
            }
          </div>
        </div>

        <p class="switch">
          @if (portal() === 'customer') {
            No account? <a (click)="mode.set('register')">Sign up</a>
          }
          · <a routerLink="/">continue as guest</a>
        </p>
      }
    </div>
  `,
  styles: [`
    .card { max-width: 460px; margin: 3rem auto; border: 1px solid #e9ecef;
      border-radius: 12px; padding: 2rem; background: #fff; }
    h1 { margin-top: 0; }
    .tabs { display: flex; gap: .5rem; margin-bottom: 1rem; }
    .tab { flex: 1; padding: .55rem; border: 1px solid #dee2e6; border-radius: 8px;
      background: #fff; font: inherit; cursor: pointer; }
    .tab.active { background: #e8590c; border-color: #e8590c; color: #fff; font-weight: 600; }
    .form { display: flex; flex-direction: column; gap: .75rem; }
    input { padding: .6rem .75rem; border: 1px solid #dee2e6; border-radius: 8px; font: inherit; }
    .primary { background: #e8590c; color: #fff; border: 0; border-radius: 8px;
      padding: .7rem; font-size: 1rem; font-weight: 600; cursor: pointer; }
    .primary:disabled { opacity: .6; }
    .error { color: #c92a2a; }
    .demo { margin-top: 1.25rem; border-top: 1px dashed #dee2e6; padding-top: 1rem; }
    .demo h3 { margin: 0 0 .6rem; font-size: .85rem; text-transform: uppercase;
      letter-spacing: .04em; color: #868e96; }
    .demo-grid { display: flex; flex-wrap: wrap; gap: .5rem; }
    .demo-btn { padding: .4rem .7rem; border: 1px solid #e8590c; color: #e8590c;
      border-radius: 999px; background: #fff; font-size: .85rem; cursor: pointer; }
    .demo-btn:hover { background: #fff4e6; }
    .demo-btn:disabled { opacity: .6; }
    .switch { margin-top: 1rem; font-size: .9rem; }
    a { color: #e8590c; cursor: pointer; }
  `],
})
export class LoginComponent {
  private auth = inject(AuthService);
  private router = inject(Router);
  private route = inject(ActivatedRoute);

  portal = signal<Portal>('customer');
  mode = signal<'login' | 'register'>('login');
  readonly portals: Portal[] = ['customer', 'employee', 'partner'];
  readonly portalLabels = PORTAL_LABELS;
  readonly demoAccounts = DEMO_ACCOUNTS;

  email = '';
  password = '';
  busy = signal(false);
  error = signal<string | null>(null);

  submit() {
    this.busy.set(true);
    this.error.set(null);
    const registering = this.portal() === 'customer' && this.mode() === 'register';
    const req = registering
      ? this.auth.register(this.email, this.password)
      : this.auth.login(this.email, this.password);
    req.subscribe({
      next: res => this.afterLogin(res.user),
      error: e => {
        this.error.set(e.error?.error?.message || 'Authentication failed');
        this.busy.set(false);
      },
    });
  }

  quickSignIn(email: string, password: string) {
    this.email = email;
    this.password = password;
    this.submit();
  }

  private afterLogin(user: AuthUser) {
    const returnUrl = this.route.snapshot.queryParamMap.get('returnUrl');
    if (returnUrl && returnUrl.startsWith('/') && !returnUrl.startsWith('//')) {
      this.router.navigateByUrl(returnUrl);
      return;
    }
    switch (user.role) {
      case 'delivery_partner':
        this.router.navigate(['/partner']);
        break;
      case 'admin':
        this.router.navigate(['/dashboard']);
        break;
      case 'kitchen_operator':
      case 'chef':
        this.router.navigate(user.kitchen_id ? ['/kitchen', user.kitchen_id] : ['/']);
        break;
      default:
        this.router.navigate(['/']);
    }
  }
}
