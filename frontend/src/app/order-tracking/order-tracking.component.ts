import { Component, inject, signal, OnInit, OnDestroy } from '@angular/core';
import { CommonModule } from '@angular/common';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { Subscription } from 'rxjs';
import { ApiService } from '../core/api.service';
import { SseService } from '../core/sse.service';
import { ORDER_STATUS_FLOW, Order } from '../core/models';

interface SseMessage {
  type: string;
  order?: Order;
  event?: { to_status: string; actor: string; created_at: string | null };
}

@Component({
  selector: 'app-order-tracking',
  imports: [CommonModule, RouterLink],
  template: `
    <div class="head">
      <h1>Order {{ order()?.order_number }}</h1>
      <a routerLink="/restaurants">← Restaurants</a>
    </div>

    @if (order(); as o) {
      <div class="status-banner" [class]="'status-' + o.status.toLowerCase()">
        <strong>{{ label(o.status) }}</strong>
        @if (o.payment?.provider === 'stripe' && o.payment.status === 'PENDING') {
          <span>Complete payment in Stripe Checkout. We’ll confirm your order as soon as payment is verified.</span>
        }
        @if (o.payment?.status === 'FAILED') { <span>Payment was not completed. Return to your cart to try again.</span> }
        @if (o.estimated_ready_at && !isTerminal(o.status)) {
          <span>Estimated ready: {{ o.estimated_ready_at | date:'shortTime' }}</span>
        }
        @if (o.payment) { <span class="muted">Payment: {{ o.payment.status }}</span> }
      </div>

      <div class="timeline">
        @for (s of flow; track s) {
          <div class="step" [class.done]="stepIndex(o.status) > indexOf(s)"
               [class.current]="o.status === s">
            <div class="dot"></div>
            <div>{{ label(s) }}</div>
          </div>
        }
        @if (isTerminal(o.status) && o.status !== 'DELIVERED') {
          <div class="step current"><div class="dot"></div><div>{{ label(o.status) }}</div></div>
        }
      </div>

      <div class="grid">
        <div>
          <h2>Items</h2>
          @for (i of o.items; track i.id) {
            <div class="line">
              <div>
                <strong>{{ i.quantity }}× {{ i.name }}</strong>
                @for (op of i.options; track $index) {
                  <div class="muted">+ {{ op.name }}</div>
                }
                @if (i.notes) { <div class="muted">“{{ i.notes }}”</div> }
              </div>
              <div>{{ money(i.line_total) }}</div>
            </div>
          }

          <h2>Delivery</h2>
          <div>{{ o.delivery_address['line1'] }}<br />
            {{ o.delivery_address['city'] }} {{ o.delivery_address['zip'] }}<br />
            @if (o.delivery_address['instructions']) { <span class="muted">{{ o.delivery_address['instructions'] }}</span><br /> }
            @if (o.delivery_notes) { <span class="muted">Kitchen note: {{ o.delivery_notes }}</span> }
          </div>
        </div>

        <aside class="summary">
          <div class="row-line"><span>Subtotal</span><span>{{ money(o.subtotal) }}</span></div>
          <div class="row-line"><span>Delivery</span><span>{{ money(o.delivery_fee) }}</span></div>
          <div class="row-line"><span>Tax</span><span>{{ money(o.tax_amount) }}</span></div>
          <div class="row-line total"><span>Total</span><span>{{ money(o.total) }}</span></div>

          @if (canCancel(o)) {
            <button class="danger" (click)="cancel(o)" [disabled]="cancelling()">
              {{ cancelling() ? 'Cancelling…' : 'Cancel order' }}
            </button>
          }
          @if (error()) { <p class="error">{{ error() }}</p> }
        </aside>
      </div>

      <h2>Timeline</h2>
      <ul class="events">
        @for (e of o.events ?? []; track e.id) {
          <li><span class="muted">{{ e.created_at | date:'MMM d, HH:mm:ss' }}</span>
            {{ e.from_status ? label(e.from_status) + ' → ' : '' }}{{ label(e.to_status) }}
            <span class="muted">· {{ e.actor }}</span></li>
        }
      </ul>
    } @else if (loading()) {
      <div class="loading" role="status">Loading your order…</div>
    } @else {
      <div class="not-found"><strong>We couldn’t find this order.</strong><p>{{ error() }}</p><a routerLink="/restaurants">Browse restaurants</a></div>
    }
  `,
  styles: [`
    .head { display: flex; justify-content: space-between; align-items: center; }
    .head h1 { font: 500 clamp(1.8rem, 4vw, 2.5rem) Georgia, serif; letter-spacing: -.04em; }
    .head a { color: #985139; text-decoration: none; }
    .loading, .not-found { margin: 2rem 0; padding: 1.5rem; border: 1px solid #e7e3da; border-radius: 14px; background: white; color: #66675f; }
    .not-found strong { color: #30332b; }
    .not-found a { color: #985139; }
    .status-banner { display: flex; gap: 1.5rem; align-items: center; padding: 1rem 1.25rem;
      border-radius: 10px; margin: 1rem 0; background: #e7f5ff; }
    .status-delivered { background: #d3f9d8; }
    .status-cancelled, .status-failed { background: #ffe3e3; }
    .muted { color: #868e96; font-size: .85rem; }
    .timeline { display: flex; gap: .5rem; margin: 1.5rem 0; flex-wrap: wrap; }
    .step { display: flex; align-items: center; gap: .4rem; color: #adb5bd; font-size: .85rem; }
    .step .dot { width: 10px; height: 10px; border-radius: 50%; background: #dee2e6; }
    .step.done { color: #2b8a3e; }
    .step.done .dot { background: #40c057; }
    .step.current { color: #e8590c; font-weight: 600; }
    .step.current .dot { background: #e8590c; }
    .grid { display: grid; grid-template-columns: 1fr 280px; gap: 2rem; align-items: start; }
    @media (max-width: 800px) { .grid { grid-template-columns: 1fr; } }
    .line { display: flex; justify-content: space-between; padding: .6rem 0; border-bottom: 1px solid #f1f3f5; }
    .summary { border: 1px solid #e9ecef; border-radius: 12px; padding: 1.25rem; }
    .row-line { display: flex; justify-content: space-between; padding: .25rem 0; }
    .row-line.total { font-weight: 700; border-top: 1px solid #e9ecef; margin-top: .5rem; padding-top: .5rem; }
    .danger { width: 100%; margin-top: 1rem; background: #fff; color: #c92a2a;
      border: 1px solid #ffc9c9; border-radius: 8px; padding: .6rem; cursor: pointer; }
    .error { color: #c92a2a; }
    .events { list-style: none; padding: 0; }
    .events li { padding: .35rem 0; border-bottom: 1px solid #f1f3f5; }
  `],
})
export class OrderTrackingComponent implements OnInit, OnDestroy {
  private route = inject(ActivatedRoute);
  private api = inject(ApiService);
  private sse = inject(SseService);

  order = signal<Order | null>(null);
  cancelling = signal(false);
  error = signal<string | null>(null);
  flow = ORDER_STATUS_FLOW;
  private sub?: Subscription;
  private orderId = 0;
  private pollTimer?: ReturnType<typeof setInterval>;
  private loading = signal(true);
  private pollInFlight = false;

  ngOnInit() {
    this.orderId = Number(this.route.snapshot.paramMap.get('id'));
    if (!Number.isInteger(this.orderId) || this.orderId < 1) {
      this.error.set('That order number is not valid.');
      this.loading.set(false);
      return;
    }
    this.load();
    this.sub = this.sse.stream<SseMessage>(this.api.orderStreamUrl(this.orderId)).subscribe({
      next: m => {
        if (m.type === 'snapshot' && m.order) this.order.set(m.order);
        else if (m.type === 'order_event' && m.event) this.load();
      },
      error: () => {}, // SSE auto-reconnects; polling GET below covers gaps
    });
    // Safety net: refresh every 15s in case SSE drops silently
    this.pollTimer = setInterval(() => this.load(), 15000);
  }

  ngOnDestroy() { this.sub?.unsubscribe(); if (this.pollTimer) clearInterval(this.pollTimer); }

  private load() {
    if (this.pollInFlight) return;
    this.pollInFlight = true;
    this.api.getOrder(this.orderId).subscribe({
      next: o => { this.order.set(o); this.loading.set(false); this.error.set(null); this.pollInFlight = false; },
      error: e => {
        this.loading.set(false);
        this.error.set(e.error?.error?.message || 'Could not load this order.');
        this.pollInFlight = false;
      },
    });
  }

  money(v: string | number) { return `$${Number(v).toFixed(2)}`; }
  label(s: string) { return s.replace(/_/g, ' ').toLowerCase().replace(/\b\w/g, c => c.toUpperCase()); }
  indexOf(s: string) { return this.flow.indexOf(s); }
  stepIndex(status: string) {
    const i = this.flow.indexOf(status);
    return i === -1 ? 0 : i;
  }
  isTerminal(s: string) { return ['DELIVERED', 'CANCELLED', 'FAILED'].includes(s); }
  canCancel(o: Order) { return !this.isTerminal(o.status) && o.status !== 'OUT_FOR_DELIVERY'; }

  cancel(o: Order) {
    if (!confirm('Cancel this order?')) return;
    this.cancelling.set(true);
    this.api.cancelOrder(o.id, o.version, 'customer request').subscribe({
      next: updated => { this.order.set(updated); this.cancelling.set(false); },
      error: e => { this.error.set(e.error?.error?.message || 'Cancel failed'); this.cancelling.set(false); },
    });
  }
}
