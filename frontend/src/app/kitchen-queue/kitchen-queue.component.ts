import { Component, inject, signal, OnInit, OnDestroy } from '@angular/core';
import { CommonModule } from '@angular/common';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { Subscription } from 'rxjs';
import { ApiService } from '../core/api.service';
import { SseService } from '../core/sse.service';
import { NEXT_STATUS, Order } from '../core/models';

interface QueueMessage {
  type: string;
  orders?: { id: number; order_number: string; status: string; version: number;
             created_at: string | null; total: string; items_count: number }[];
}

const STATUS_ORDER = ['PENDING', 'CONFIRMED', 'PREPARING', 'READY', 'OUT_FOR_DELIVERY'];

@Component({
  selector: 'app-kitchen-queue',
  imports: [CommonModule, RouterLink],
  template: `
    <div class="head">
      <h1>Kitchen queue</h1>
      <span class="muted">Kitchen #{{ kitchenId }} · live updates</span>
      <a routerLink="/">← Customer view</a>
    </div>

    <div class="board">
      @for (col of columns; track col.status) {
        <div class="column">
          <h3>{{ label(col.status) }} <span class="count">{{ col.orders.length }}</span></h3>
          @for (o of col.orders; track o.id) {
            <div class="card">
              <div class="card-head">
                <strong>#{{ o.order_number }}</strong>
                <span class="muted">{{ o.total }}</span>
              </div>
              <div class="muted">{{ itemCount(o) }} item(s) · v{{ o.version }}</div>
              <div class="actions">
                @if (o.status === 'PENDING') {
                  <button class="primary" (click)="advance(o, 'CONFIRMED')">Accept</button>
                }
                @if (next(o.status); as ns) {
                  <button class="primary" (click)="advance(o, ns)">{{ label(ns) }}</button>
                }
                <button class="danger" (click)="cancel(o)">Cancel</button>
                <a class="link" [routerLink]="['/orders', o.id]">Details</a>
              </div>
            </div>
          } @empty {
            <p class="muted empty">—</p>
          }
        </div>
      }
    </div>

    @if (error()) {
      <p class="error">{{ error() }}</p>
      @if (error()?.includes('role')) {
        <p class="muted">Kitchen staff must <a routerLink="/login">sign in</a> with a kitchen-operator or admin account (e.g. kitchen&#64;cloudkitchen.dev).</p>
      }
    }
  `,
  styles: [`
    .head { display: flex; align-items: baseline; gap: 1rem; }
    .muted { color: #868e96; font-size: .85rem; }
    .board { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 1rem; margin-top: 1rem; }
    .column { background: #f8f9fa; border-radius: 12px; padding: .75rem; min-height: 200px; }
    .column h3 { margin: 0 0 .75rem; font-size: .95rem; }
    .count { background: #dee2e6; border-radius: 999px; padding: .05rem .5rem; font-size: .8rem; }
    .card { background: #fff; border: 1px solid #e9ecef; border-radius: 8px; padding: .7rem; margin-bottom: .6rem; }
    .card-head { display: flex; justify-content: space-between; }
    .actions { display: flex; flex-wrap: wrap; gap: .4rem; margin-top: .5rem; }
    button { border: 1px solid #dee2e6; background: #fff; border-radius: 6px; padding: .3rem .6rem; font-size: .8rem; cursor: pointer; }
    button.primary { background: #2f9e44; color: #fff; border-color: #2f9e44; }
    button.danger { color: #c92a2a; border-color: #ffc9c9; }
    .link { font-size: .8rem; align-self: center; }
    .empty { text-align: center; }
    .error { color: #c92a2a; }
  `],
})
export class KitchenQueueComponent implements OnInit, OnDestroy {
  private route = inject(ActivatedRoute);
  private api = inject(ApiService);
  private sse = inject(SseService);

  kitchenId = 0;
  orders = signal<Order[]>([]);
  error = signal<string | null>(null);
  columns = STATUS_ORDER.map(status => ({ status, orders: [] as Order[] }));
  private subs: Subscription[] = [];

  ngOnInit() {
    this.kitchenId = Number(this.route.snapshot.paramMap.get('kitchenId'));
    this.load();

    this.subs.push(
      this.sse.stream<QueueMessage>(this.api.kitchenStreamUrl(this.kitchenId)).subscribe({
        next: m => {
          if (m.type === 'queue' && m.orders) {
            // Queue snapshots carry summary fields only; hydrate full orders lazily via load()
            this.load();
          }
        },
        error: () => {},
      }),
    );
  }

  ngOnDestroy() { this.subs.forEach(s => s.unsubscribe()); }

  private load() {
    this.api.kitchenQueue(this.kitchenId).subscribe({
      next: r => {
        this.orders.set(r.orders);
        this.columns = STATUS_ORDER.map(status => ({
          status,
          orders: r.orders.filter(o => o.status === status),
        }));
      },
      error: e => this.error.set(e.error?.error?.message || 'Failed to load queue'),
    });
  }

  label(s: string) { return s.charAt(0) + s.slice(1).toLowerCase().replace(/_/g, ' '); }
  itemCount(o: Order) { return o.items.reduce((n, i) => n + i.quantity, 0); }
  next(status: string) { return NEXT_STATUS[status]; }

  advance(o: Order, to: string) {
    this.api.transitionOrder(o.id, to, o.version).subscribe({
      next: () => this.load(),
      error: e => this.error.set(e.error?.error?.message || 'Transition failed'),
    });
  }

  cancel(o: Order) {
    if (!confirm(`Cancel order ${o.order_number}?`)) return;
    this.api.cancelOrder(o.id, o.version, 'kitchen cancelled').subscribe({
      next: () => this.load(),
      error: e => this.error.set(e.error?.error?.message || 'Cancel failed'),
    });
  }
}
