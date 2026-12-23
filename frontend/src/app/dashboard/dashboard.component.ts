import { Component, inject, signal, OnInit } from '@angular/core';
import { CommonModule } from '@angular/common';
import { RouterLink } from '@angular/router';
import { DomSanitizer, SafeResourceUrl } from '@angular/platform-browser';
import { ApiService } from '../core/api.service';
import { AuthService } from '../core/auth.service';
import { environment } from '../../environments/environment';

@Component({
  selector: 'app-dashboard',
  imports: [CommonModule, RouterLink],
  template: `
    <h1>Management dashboard</h1>
    @if (!auth.isLoggedIn()) {
      <p><a routerLink="/login">Sign in</a> with an admin account.</p>
    } @else if (auth.user()?.role !== 'admin') {
      <p class="error">Admin role required.</p>
    } @else if (lookerStudioUrl) {
      <section class="looker-panel">
        <h2>Analytics</h2>
        <iframe
          [src]="lookerStudioUrl"
          title="Looker Studio management dashboard"
          allowfullscreen>
        </iframe>
      </section>
    } @else if (data(); as d) {
      <div class="kpis">
        <div class="kpi"><span class="num">{{ d.totals.orders }}</span><span class="lbl">Total orders</span></div>
        <div class="kpi"><span class="num">{{ usd(d.totals.revenue) }}</span><span class="lbl">Revenue (paid)</span></div>
        <div class="kpi"><span class="num">{{ usd(d.totals.delivered_revenue) }}</span><span class="lbl">Delivered revenue</span></div>
        <div class="kpi"><span class="num">{{ d.totals.active_orders }}</span><span class="lbl">Active orders</span></div>
        <div class="kpi"><span class="num">{{ d.totals.customers }}</span><span class="lbl">Customers</span></div>
        <div class="kpi"><span class="num">{{ d.totals.registered_customers }}</span><span class="lbl">Registered</span></div>
      </div>

      <div class="grid">
        <section>
          <h2>Revenue — last 7 days</h2>
          <table>
            <tr><th>Date</th><th>Revenue</th></tr>
            @for (r of d.revenue_7d; track r.date) {
              <tr><td>{{ r.date }}</td><td>{{ usd(r.revenue) }}</td></tr>
            }
          </table>
        </section>

        <section>
          <h2>Orders by status</h2>
          <table>
            <tr><th>Status</th><th>Count</th></tr>
            @for (s of d.orders_by_status; track s.status) {
              <tr><td>{{ s.status }}</td><td>{{ s.count }}</td></tr>
            }
          </table>
        </section>
      </div>

      <div class="grid">
        <section>
          <h2>Top items</h2>
          <table>
            <tr><th>Item</th><th>Qty</th><th>Revenue</th></tr>
            @for (i of d.top_items; track i.name) {
              <tr><td>{{ i.name }}</td><td>{{ i.quantity }}</td><td>{{ usd(i.revenue) }}</td></tr>
            }
          </table>
        </section>

        <section>
          <h2>By kitchen</h2>
          <table>
            <tr><th>Kitchen</th><th>Orders</th><th>Revenue</th></tr>
            @for (k of d.per_kitchen; track k.kitchen_id) {
              <tr>
                <td><a [routerLink]="['/kitchen', k.kitchen_id]">{{ k.name }}</a></td>
                <td>{{ k.orders }}</td><td>{{ usd(k.revenue) }}</td>
              </tr>
            }
          </table>
        </section>
      </div>
    } @else {
      <p class="muted">Loading…</p>
    }
  `,
  styles: [`
    .kpis { display: flex; flex-wrap: wrap; gap: .75rem; margin: 1rem 0; }
    .kpi { border: 1px solid #e9ecef; border-radius: 10px; padding: .8rem 1rem;
      min-width: 130px; background: #fff; }
    .kpi .num { display: block; font-size: 1.4rem; font-weight: 700; color: #e8590c; }
    .kpi .lbl { font-size: .8rem; color: #868e96; }
    .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr));
      gap: 1.5rem; }
    table { border-collapse: collapse; width: 100%; }
    th, td { border: 1px solid #eee; padding: .4rem .7rem; text-align: left; font-size: .9rem; }
    h2 { font-size: 1rem; }
    .muted { color: #868e96; }
    .error { color: #c92a2a; }
    a { color: #e8590c; }
    .looker-panel { margin-top: 1rem; }
    .looker-panel iframe { display: block; width: 100%; min-height: 75vh; border: 0; }
  `],
})
export class DashboardComponent implements OnInit {
  api = inject(ApiService);
  auth = inject(AuthService);
  private sanitizer = inject(DomSanitizer);
  lookerStudioUrl: SafeResourceUrl | null = this.safeLookerStudioUrl(environment.lookerStudioEmbedUrl);
  data = signal<any>(null);

  private safeLookerStudioUrl(value: string): SafeResourceUrl | null {
    if (!value) return null;
    try {
      const url = new URL(value);
      if (url.protocol !== 'https:' || url.hostname !== 'lookerstudio.google.com' ||
          !url.pathname.startsWith('/embed/reporting/')) return null;
      return this.sanitizer.bypassSecurityTrustResourceUrl(url.toString());
    } catch {
      return null;
    }
  }

  usd(v: any): string {
    return "$" + Number(v || 0).toFixed(2);
  }

  ngOnInit() {
    if (this.auth.user()?.role !== 'admin' || this.lookerStudioUrl) return;
    this.api.analytics().subscribe(r => this.data.set(r));
  }
}
