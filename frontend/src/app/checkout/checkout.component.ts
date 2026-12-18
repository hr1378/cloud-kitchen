import { Component, inject, signal, OnInit, effect } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { ApiService } from '../core/api.service';
import { CartService } from '../core/cart.service';
import { Quote } from '../core/models';

@Component({
  selector: 'app-checkout',
  imports: [CommonModule, FormsModule, RouterLink],
  template: `
    <h1>Checkout</h1>

    @if (lines().length === 0) {
      <p>Your cart is empty. <a routerLink="/">Browse kitchens</a></p>
    } @else {
      <div class="layout">
        <div>
          <h2>Items</h2>
          @for (l of lines(); track $index) {
            <div class="line">
              <div>
                <strong>{{ l.name }}</strong>
                @if (l.options_label) { <div class="muted">{{ l.options_label }}</div> }
                <div class="muted">{{ money(l.unit_price) }} each</div>
              </div>
              <div class="qty">
                <button (click)="cart.setQty($index, l.quantity - 1)">−</button>
                <span>{{ l.quantity }}</span>
                <button (click)="cart.setQty($index, l.quantity + 1)">+</button>
              </div>
              <div class="line-total">{{ money(Number(l.unit_price) * l.quantity) }}</div>
              <button class="link" (click)="cart.remove($index)">Remove</button>
            </div>
          }

          <h2>Delivery address</h2>
          <div class="form">
            <input [(ngModel)]="addr.line1" placeholder="Street address" />
            <input [(ngModel)]="addr.line2" placeholder="Apt / suite (optional)" />
            <div class="row">
              <input [(ngModel)]="addr.city" placeholder="City" />
              <input [(ngModel)]="addr.zip" placeholder="ZIP" style="max-width:10rem" />
            </div>
            <input [(ngModel)]="addr.instructions" placeholder="Delivery instructions (optional)" />
            <textarea [(ngModel)]="notes" placeholder="Order notes for the kitchen (optional)" rows="2"></textarea>
          </div>
        </div>

        <aside class="summary">
          <h2>Summary</h2>
          @if (quote(); as q) {
            <div class="row-line"><span>Subtotal</span><span>{{ money(q.subtotal) }}</span></div>
            <div class="row-line"><span>Delivery</span><span>{{ money(q.delivery_fee) }}</span></div>
            <div class="row-line"><span>Tax</span><span>{{ money(q.tax_amount) }}</span></div>
            <div class="row-line total"><span>Total</span><span>{{ money(q.total) }}</span></div>
          } @else if (quoteError()) {
            <p class="error">{{ quoteError() }}</p>
          } @else {
            <p class="muted">Calculating…</p>
          }
          <button class="primary" (click)="placeOrder()" [disabled]="submitting() || !canSubmit()">
            {{ submitting() ? 'Placing order…' : 'Place order' }}
          </button>
          @if (error()) { <p class="error">{{ error() }}</p> }
        </aside>
      </div>
    }
  `,
  styles: [`
    .layout { display: grid; grid-template-columns: 1fr 320px; gap: 2rem; align-items: start; }
    @media (max-width: 800px) { .layout { grid-template-columns: 1fr; } }
    .line { display: grid; grid-template-columns: 1fr auto auto auto; gap: .75rem; align-items: center;
      padding: .75rem 0; border-bottom: 1px solid #f1f3f5; }
    .qty { display: flex; align-items: center; gap: .5rem; }
    .qty button { width: 1.8rem; height: 1.8rem; border-radius: 6px; border: 1px solid #dee2e6; background: #fff; cursor: pointer; }
    .line-total { min-width: 4rem; text-align: right; font-weight: 600; }
    .link { border: 0; background: none; color: #c92a2a; cursor: pointer; text-decoration: underline; }
    .muted { color: #868e96; font-size: .85rem; }
    .form { display: flex; flex-direction: column; gap: .6rem; max-width: 480px; }
    .row { display: flex; gap: .6rem; }
    input, textarea { padding: .55rem .7rem; border: 1px solid #dee2e6; border-radius: 8px; font: inherit; }
    .summary { border: 1px solid #e9ecef; border-radius: 12px; padding: 1.25rem; position: sticky; top: 1rem; }
    .row-line { display: flex; justify-content: space-between; padding: .3rem 0; }
    .row-line.total { font-size: 1.15rem; font-weight: 700; border-top: 1px solid #e9ecef; margin-top: .5rem; padding-top: .6rem; }
    .primary { width: 100%; margin-top: 1rem; background: #e8590c; color: #fff; border: 0;
      border-radius: 8px; padding: .8rem; font-size: 1rem; font-weight: 600; cursor: pointer; }
    .primary:disabled { opacity: .5; cursor: default; }
    .error { color: #c92a2a; }
  `],
})
export class CheckoutComponent implements OnInit {
  private api = inject(ApiService);
  private router = inject(Router);
  cart = inject(CartService);

  lines = this.cart.lines;
  kitchenId = signal<number | null>(null);
  quote = signal<Quote | null>(null);
  quoteError = signal<string | null>(null);
  submitting = signal(false);
  error = signal<string | null>(null);

  addr = { line1: '', line2: '', city: '', zip: '', instructions: '' };
  notes = '';
  protected readonly Number = Number;

  ngOnInit() {
    // Kitchen id is tracked via the most recent menu visit
    const kid = Number(sessionStorage.getItem('ck-kitchen-id') || '0');
    if (!kid) { this.router.navigate(['/']); return; }
    this.kitchenId.set(kid);
  }

  // Re-price whenever cart contents or kitchen change
  private quoteFx = effect(() => {
    this.lines();
    this.kitchenId();
    this.refreshQuote();
  });

  money(v: string | number) { return `$${Number(v).toFixed(2)}`; }

  private payload() {
    return this.lines().map(l => ({
      menu_item_id: l.menu_item_id,
      quantity: l.quantity,
      options: l.options,
      notes: l.notes,
    }));
  }

  refreshQuote() {
    const kid = this.kitchenId();
    if (!kid) return;
    this.api.quote(kid, this.payload()).subscribe({
      next: q => { this.quote.set(q); this.quoteError.set(null); },
      error: e => this.quoteError.set(e.error?.error?.message || 'Could not price cart'),
    });
  }

  canSubmit(): boolean {
    return !!this.addr.line1 && !!this.addr.city && !!this.quote() && this.lines().length > 0;
  }

  // One key per checkout visit: retries after a lost response replay the
  // stored result instead of double-charging (backend Idempotency-Key).
  private idemKey = crypto.randomUUID();

  placeOrder() {
    const kid = this.kitchenId();
    if (!kid || this.submitting()) return;
    this.submitting.set(true);
    this.error.set(null);
    this.api.checkout({
      kitchen_id: kid,
      items: this.payload(),
      delivery_address: {
        line1: this.addr.line1,
        line2: this.addr.line2 || undefined,
        city: this.addr.city,
        zip: this.addr.zip || undefined,
        instructions: this.addr.instructions || undefined,
      } as Record<string, string>,
      delivery_notes: this.notes || undefined,
    }, this.idemKey).subscribe({
      next: o => {
        this.cart.clear();
        this.router.navigate(['/orders', o.id]);
      },
      error: e => {
        this.error.set(e.error?.error?.message || 'Order failed');
        this.submitting.set(false);
        this.refreshQuote();
      },
    });
  }
}
