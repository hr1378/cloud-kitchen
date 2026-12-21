import { Component, inject, signal, OnInit } from '@angular/core';
import { CommonModule } from '@angular/common';
import { RouterLink } from '@angular/router';
import { ApiService } from '../core/api.service';
import { AuthService } from '../core/auth.service';
import { Order } from '../core/models';

@Component({
  selector: 'app-order-history',
  imports: [CommonModule, RouterLink],
  template: `
    @if (!auth.isLoggedIn() || auth.user()?.role !== 'customer') {
      <section class="sign-in-card">
        <p class="eyebrow">ORDER HISTORY</p>
        <h1>Sign in to see your orders</h1>
        <p>Your past orders live on your account.</p>
        <a class="browse" [routerLink]="['/login']" [queryParams]="{ returnUrl: '/orders' }">Sign in to continue</a>
      </section>
    } @else {
      <p class="eyebrow">ACCOUNT</p>
      <h1>Order history</h1>

      @if (loading()) {
        <p class="muted" role="status">Loading your orders…</p>
      } @else if (error()) {
        <div class="card error-card"><p class="error">{{ error() }}</p>
          <button class="retry" (click)="load()">Try again</button></div>
      } @else if (!orders().length) {
        <div class="empty"><h2>No orders yet</h2>
          <p>When you place your first order it will show up here.</p>
          <a class="browse" routerLink="/restaurants">Browse restaurants</a></div>
      } @else {
        @for (o of orders(); track o.id) {
          <a class="order-card" [routerLink]="['/orders', o.id]">
            <div class="order-head">
              <div>
                <strong>{{ o.order_number }}</strong>
                <span class="muted"> · {{ o.kitchen_name || 'Kitchen' }}</span>
              </div>
              <span class="status" [class]="'status-' + o.status.toLowerCase()">{{ label(o.status) }}</span>
            </div>
            <div class="order-meta">
              <span>{{ o.created_at | date:'MMM d, y · h:mm a' }}</span>
              <span>{{ o.items.length }} {{ o.items.length === 1 ? 'item' : 'items' }}</span>
              <span class="total">{{ money(o.total) }}</span>
            </div>
            <div class="items-preview muted">
              {{ preview(o) }}
            </div>
          </a>
        }
      }
    }
  `,
  styles: [`
    h1 { font: 500 clamp(2rem, 4vw, 2.8rem) Georgia, serif; letter-spacing: -.04em; margin: 0 0 1.4rem; }
    .eyebrow { color: #a45a38; font-size: .72rem; font-weight: 800; letter-spacing: .16em; margin-bottom: .25rem; }
    .muted { color: #868e96; font-size: .85rem; }
    .order-card { display: block; border: 1px solid #e9ecef; border-radius: 12px;
      padding: 1rem 1.25rem; margin-bottom: .75rem; background: #fff; text-decoration: none; color: inherit; }
    .order-card:hover { border-color: #adb5bd; }
    .order-head { display: flex; justify-content: space-between; align-items: center; gap: 1rem; }
    .status { font-size: .75rem; font-weight: 700; padding: .2rem .6rem; border-radius: 999px;
      background: #e7f5ff; color: #1971c2; white-space: nowrap; }
    .status-delivered { background: #d3f9d8; color: #2b8a3e; }
    .status-cancelled, .status-failed { background: #ffe3e3; color: #c92a2a; }
    .status-preparing, .status-confirmed { background: #fff3bf; color: #e67700; }
    .status-ready, .status-out_for_delivery { background: #ffe8cc; color: #d9480f; }
    .order-meta { display: flex; gap: 1rem; margin-top: .4rem; font-size: .85rem; color: #55564f; }
    .order-meta .total { margin-left: auto; font-weight: 700; color: #212529; }
    .items-preview { margin-top: .35rem; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
    .empty, .card { max-width: 520px; margin: 3rem auto; padding: 2.5rem; text-align: center;
      border: 1px solid #e7e3da; border-radius: 18px; background: white; }
    .empty h2 { font: 500 1.7rem Georgia, serif; }
    .browse { display: inline-block; margin-top: 1rem; padding: .75rem 1rem; color: white;
      background: #344e41; border-radius: 10px; text-decoration: none; }
    .error { color: #c92a2a; }
    .error-card { text-align: left; }
    .retry { background: none; border: 0; color: #965033; text-decoration: underline; cursor: pointer; }
  `],
})
export class OrderHistoryComponent implements OnInit {
  private api = inject(ApiService);
  auth = inject(AuthService);

  orders = signal<Order[]>([]);
  loading = signal(false);
  error = signal<string | null>(null);

  ngOnInit() { this.load(); }

  load() {
    if (this.auth.user()?.role !== 'customer') return;
    this.loading.set(true);
    this.error.set(null);
    this.api.listOrders().subscribe({
      next: r => { this.orders.set(r.orders); this.loading.set(false); },
      error: e => {
        this.loading.set(false);
        this.error.set(e.error?.error?.message || 'Could not load your orders.');
      },
    });
  }

  money(v: string | number) { return `$${Number(v).toFixed(2)}`; }
  label(s: string) { return s.replace(/_/g, ' ').toLowerCase().replace(/\b\w/g, c => c.toUpperCase()); }
  preview(o: Order): string {
    return o.items.map(i => `${i.quantity}× ${i.name}`).join(', ');
  }
}
