import { Component, effect, inject, signal, OnInit, OnDestroy } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { ApiService } from '../core/api.service';
import { CartService } from '../core/cart.service';
import { AuthService } from '../core/auth.service';
import { Kitchen, Quote } from '../core/models';
import { Subscription, debounceTime, distinctUntilChanged, Subject, switchMap, catchError, of } from 'rxjs';

@Component({
  selector: 'app-checkout',
  imports: [CommonModule, FormsModule, RouterLink],
  template: `
    @if (!auth.isLoggedIn() || auth.user()?.role !== 'customer') {
      <section class="sign-in-card">
        <p class="eyebrow">YOUR CART, SAVED</p>
        <h1>Sign in to see your cart</h1>
        <p>Your cart is saved to your account and stays with you across devices.</p>
        <a class="browse" [routerLink]="['/login']" [queryParams]="{ returnUrl: '/cart' }">Sign in to continue</a>
        <p class="small">New here? <a [routerLink]="['/login']" [queryParams]="{ returnUrl: '/cart' }">Create an account</a></p>
      </section>
    } @else if (cart.loading()) {
      <section class="sign-in-card" role="status">Loading your saved cart…</section>
    } @else if (cart.syncPending()) {
      <section class="sign-in-card" role="status">Saving your cart…</section>
    } @else if (cart.syncError()) {
      <section class="sign-in-card error"><h2>We couldn’t save your cart</h2><p>{{ cart.syncError() }}</p><button class="browse" (click)="cart.retrySync()">Retry save</button><button class="retry" (click)="cart.hydrate()">Reload saved cart</button></section>
    } @else {
    <p class="eyebrow">ALMOST THERE</p><h1>Your cart</h1>

    @if (lines().length === 0) {
      <div class="empty"><h2>Your cart is waiting</h2><p>Add a few favorites and we’ll bring them to you.</p><a class="browse" routerLink="/restaurants">Browse restaurants</a></div>
    } @else {
      <div class="kitchen-note">
        <span>Ordering from <strong>{{ kitchenName() || 'your selected restaurant' }}</strong></span>
        <button (click)="startNewRestaurant()">Start a different order</button>
      </div>
      <div class="layout">
        <div>
          <div class="section-head"><h2>Your items <span class="item-count">{{ cart.count() }}</span></h2><button class="text-button" (click)="clearCart()">Clear cart</button></div>
          @for (l of lines(); track $index) {
            <div class="line">
              <div>
                <strong>{{ l.name }}</strong>
                @if (l.options_label) { <div class="muted">{{ l.options_label }}</div> }
                <div class="muted">{{ money(l.unit_price) }} each</div>
              </div>
              <div class="qty">
                <button [attr.aria-label]="'Decrease ' + l.name" (click)="cart.setQty($index, l.quantity - 1)">−</button>
                <span>{{ l.quantity }}</span>
                <button [attr.aria-label]="'Increase ' + l.name" [disabled]="l.quantity >= 50" (click)="cart.setQty($index, l.quantity + 1)">+</button>
              </div>
              <div class="line-total">{{ money(Number(l.unit_price) * l.quantity) }}</div>
              <button class="link" [attr.aria-label]="'Remove ' + l.name" (click)="cart.remove($index)">Remove</button>
            </div>
          }

          <h2>Delivery address</h2>
          <div class="form">
            <label>Street address<input [(ngModel)]="addr.line1" placeholder="123 Main St" autocomplete="address-line1" /></label>
            <input [(ngModel)]="addr.line2" placeholder="Apt / suite (optional)" autocomplete="address-line2" aria-label="Apartment or suite" />
            <div class="row">
              <label>City<input [(ngModel)]="addr.city" placeholder="City" autocomplete="address-level2" /></label>
              <label>ZIP code<input [(ngModel)]="addr.zip" placeholder="ZIP" autocomplete="postal-code" /></label>
            </div>
            <label>Delivery instructions <span class="muted">(optional)</span><input [(ngModel)]="addr.instructions" placeholder="Buzzer, entrance, or drop-off details" /></label>
            <label>Note for the kitchen <span class="muted">(optional)</span><textarea [(ngModel)]="notes" placeholder="Anything the kitchen should know?" rows="2"></textarea></label>
          </div>
          <h2>Promotion</h2>
          <div class="promo-row">
            <input [(ngModel)]="promoCode" placeholder="Promo code" aria-label="Promotion code" />
            <button (click)="applyPromo()" [disabled]="promoBusy()">{{ promoBusy() ? 'Checking…' : appliedPromo() ? 'Update' : 'Apply' }}</button>
            @if (appliedPromo()) { <button class="remove-promo" (click)="removePromo()">Remove</button> }
          </div>
          @if (promoMessage()) { <p class="promo-message" [class.error]="promoInvalid()">{{ promoMessage() }}</p> }

          <h2>Payment</h2>
          <div class="card-form">
            <label>Card number
              <input inputmode="numeric" placeholder="1234 5678 9012 3456" autocomplete="cc-number"
                     [ngModel]="cardNumber" (ngModelChange)="onCardNumber($event)" maxlength="19" />
            </label>
            <div class="row">
              <label>Expiry
                <input inputmode="numeric" placeholder="MM/YY" autocomplete="cc-exp"
                       [ngModel]="cardExpiry" (ngModelChange)="onCardExpiry($event)" maxlength="7" />
              </label>
              <label>CVC
                <input inputmode="numeric" placeholder="123" autocomplete="cc-csc"
                       [ngModel]="cardCvc" (ngModelChange)="cardCvc = digitsOnly($event, 4)" maxlength="4" />
              </label>
            </div>
            <label>Name on card
              <input [(ngModel)]="cardName" placeholder="Full name as shown on card" autocomplete="cc-name" />
            </label>
            @if (cardError()) { <p class="error" role="alert">{{ cardError() }}</p> }
            <p class="muted secure">🔒 Card details are checked for format only and never leave your browser.
              Live Stripe payments activate once the API keys are configured on the server.</p>
          </div>
        </div>

        <aside class="summary">
          <h2>Summary</h2>
          @if (quote(); as q) {
            <div class="row-line"><span>Subtotal</span><span>{{ money(q.subtotal) }}</span></div>
            @if (q.discount_amount && Number(q.discount_amount) > 0) {
              <div class="row-line discount"><span>Discount{{ q.promo_code ? ' · ' + q.promo_code : '' }}</span><span>−{{ money(q.discount_amount) }}</span></div>
            }
            <div class="row-line"><span>Delivery</span><span>{{ money(q.delivery_fee) }}</span></div>
            <div class="row-line"><span>Tax</span><span>{{ money(q.tax_amount) }}</span></div>
            <div class="row-line total"><span>Total</span><span>{{ money(q.total) }}</span></div>
          }
          @if (quoteError()) {
            <p class="error">{{ quoteError() }}</p>
            <button class="retry" (click)="refreshQuote()">Try pricing again</button>
          } @else if (quoting()) {
            <p class="muted">Calculating…</p>
          } @else if (!quote()) {
            <p class="muted">Add items to get a total.</p>
          }
          <p class="muted secure">🔒 Final total is recalculated securely when you place your order.</p>
          @if (cart.syncPending()) { <p class="muted" role="status">Saving your cart…</p> }
          <button class="primary" (click)="placeOrder()" [disabled]="submitting() || cart.syncPending() || !canSubmit()" [attr.aria-busy]="submitting()">
            {{ submitting() ? 'Placing order…' : cart.syncPending() ? 'Saving cart…' : 'Place order' }}
          </button>
          @if (error()) { <p class="error">{{ error() }}</p> }
        </aside>
      </div>
    }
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
    .form label { display: flex; flex-direction: column; gap: .35rem; color: #55564f; font-size: .84rem; font-weight: 600; }
    .row { display: flex; gap: .6rem; }
    .row label { flex: 1; min-width: 0; }
    input, textarea { padding: .55rem .7rem; border: 1px solid #dee2e6; border-radius: 8px; font: inherit; }
    .summary { border: 1px solid #e9ecef; border-radius: 12px; padding: 1.25rem; position: sticky; top: 1rem; }
    .row-line { display: flex; justify-content: space-between; padding: .3rem 0; }
    .row-line.total { font-size: 1.15rem; font-weight: 700; border-top: 1px solid #e9ecef; margin-top: .5rem; padding-top: .6rem; }
    .primary { width: 100%; margin-top: 1rem; background: #e8590c; color: #fff; border: 0;
      border-radius: 8px; padding: .8rem; font-size: 1rem; font-weight: 600; cursor: pointer; }
    .primary:disabled { opacity: .5; cursor: default; }
    .error { color: #c92a2a; }
    .eyebrow { color: #a45a38; font-size: .72rem; font-weight: 800; letter-spacing: .16em; margin-bottom: .25rem; }
    h1 { font: 500 clamp(2rem, 4vw, 2.8rem) Georgia, serif; letter-spacing: -.04em; margin: 0 0 1.4rem; }
    .secure { font-size: .76rem; line-height: 1.45; margin: .9rem 0 0; }
    .retry { background: none; border: 0; color: #965033; text-decoration: underline; cursor: pointer; }
    .empty { text-align: center; max-width: 480px; margin: 4rem auto; padding: 2.5rem; border: 1px solid #e7e3da; border-radius: 18px; background: white; }
    .empty h2 { font: 500 1.7rem Georgia, serif; }
    .browse { display: inline-block; margin-top: 1rem; padding: .75rem 1rem; color: white; background: #344e41; border-radius: 10px; text-decoration: none; }
    .kitchen-note { display: flex; align-items: center; justify-content: space-between; gap: 1rem; margin: -1rem 0 1.4rem; padding: .65rem .8rem; border-radius: 8px; background: #eeeee7; color: #66675f; font-size: .85rem; }
    .sign-in-card { max-width: 520px; margin: 4rem auto; padding: 2.5rem; text-align: center; border: 1px solid #e7e3da; border-radius: 18px; background: white; }
    .sign-in-card h1 { font: 500 clamp(2rem, 4vw, 2.6rem) Georgia, serif; }
    .sign-in-card > p:not(.eyebrow) { color: #74756d; line-height: 1.6; }
    .small { font-size: .85rem; }
    .small a { color: #874b31; }
    .sign-in-card.error { color: #843a2d; }
    .kitchen-note button, .text-button, .retry { color: #874b31; border: 0; background: transparent; text-decoration: underline; cursor: pointer; font: inherit; font-size: .8rem; }
    .section-head { display: flex; justify-content: space-between; align-items: center; }
    .section-head h2 { display: flex; align-items: center; gap: .5rem; }
    .item-count { display: inline-grid; place-items: center; width: 1.5rem; height: 1.5rem; border-radius: 50%; background: #ecebe3; font-size: .75rem; }
    .summary { background: #fff; }
    .summary h2 { margin-top: 0; }
    .summary .primary { background: #344e41; }
    .promo-row { display: flex; gap: .5rem; max-width: 480px; margin-top: .6rem; }
    .promo-row input { flex: 1; min-width: 0; text-transform: uppercase; }
    .promo-row button { border: 1px solid #d8d4ca; border-radius: 8px; padding: .55rem .85rem; background: white; cursor: pointer; }
    .promo-row button:disabled { opacity: .6; }
    .promo-row .remove-promo { color: #984733; }
    .promo-message { margin: .4rem 0; color: #33764b; font-size: .84rem; }
    .card-form { display: flex; flex-direction: column; gap: .6rem; max-width: 480px; }
    .card-form label { display: flex; flex-direction: column; gap: .35rem; color: #55564f; font-size: .84rem; font-weight: 600; }
    .discount { color: #33764b; }
    @media (max-width: 560px) { .line { grid-template-columns: 1fr auto; } .line-total { text-align: left; } .line .link { justify-self: end; } .row { flex-direction: column; } .kitchen-note { align-items: flex-start; flex-direction: column; } }
  `],
})
export class CheckoutComponent implements OnInit, OnDestroy {
  private api = inject(ApiService);
  private router = inject(Router);
  private route = inject(ActivatedRoute);
  auth = inject(AuthService);
  cart = inject(CartService);

  lines = this.cart.lines;
  kitchenId = signal<number | null>(null);
  quote = signal<Quote | null>(null);
  quoteError = signal<string | null>(null);
  quoting = signal(false);
  submitting = signal(false);
  error = signal<string | null>(null);
  kitchenName = signal<string | null>(null);
  promoCode = '';
  appliedPromo = signal<string | null>(null);
  promoMessage = signal<string | null>(null);
  promoInvalid = signal(false);
  promoBusy = signal(false);

  cardNumber = '';
  cardExpiry = '';
  cardCvc = '';
  cardName = '';
  cardError = signal<string | null>(null);

  addr = { line1: '', line2: '', city: '', zip: '', instructions: '' };
  notes = '';
  protected readonly Number = Number;
  private quoteChanges = new Subject<{ kitchenId: number; items: unknown[]; promoCode?: string; key: string }>();
  private quoteSub: Subscription;

  constructor() {
    effect(() => this.syncKitchenDetails());
    effect(() => {
      const kid = this.cart.kitchenId();
      const lines = this.lines();
      const loading = this.cart.loading();
      if (!loading && kid && lines.length) this.refreshQuote();
      else if (!lines.length) {
        this.quote.set(null);
        this.quoteError.set(null);
        this.quoting.set(false);
      }
    });
    this.quoteSub = this.quoteChanges.pipe(
      debounceTime(180),
      distinctUntilChanged((a, b) => a.key === b.key),
      switchMap(({ kitchenId, items, promoCode }) => this.api.quote(kitchenId, items, promoCode).pipe(
        catchError(e => of({ error: e } as const)),
      )),
    ).subscribe(result => {
      this.quoting.set(false);
      if ('error' in result) {
        this.quote.set(null);
        const message = result.error.error?.error?.message || 'Could not price cart';
        this.quoteError.set(message);
        if (this.appliedPromo() && !this.promoInvalid()) {
          this.appliedPromo.set(null);
          this.promoInvalid.set(true);
          this.promoMessage.set(message);
          this.promoCode = '';
          this.refreshQuote();
        }
      } else {
        this.quote.set(result);
        this.quoteError.set(null);
        if (result.promo_code) {
          this.promoMessage.set(`Promotion ${result.promo_code} applied.`);
          this.promoInvalid.set(false);
        }
        this.promoBusy.set(false);
      }
    });
  }

  ngOnInit() {
    if (this.route.snapshot.queryParamMap.get('payment') === 'cancelled') {
      this.error.set('Payment was cancelled. Your cart is still saved; you can try again when ready.');
      sessionStorage.removeItem(`ck-pending-order:${this.api.customerRef()}`);
    }
    if (this.route.snapshot.queryParamMap.get('payment') === 'success') {
      const pendingId = Number(sessionStorage.getItem(`ck-pending-order:${this.api.customerRef()}`));
      if (pendingId > 0) {
        sessionStorage.removeItem(`ck-pending-order:${this.api.customerRef()}`);
        this.cart.clear();
        this.router.navigate(['/orders', pendingId]);
        return;
      }
    }
    // Hydration is owned by CartService. A server cart may have a kitchen id
    // even when there is no local copy, so wait for hydration before deciding
    // whether the cart is empty or loading restaurant details.
    this.cart.hydrate();
  }

  private syncKitchenDetails() {
    const kid = this.cart.kitchenId();
    if (!kid) {
      this.kitchenId.set(null);
      this.kitchenName.set('');
      return;
    }
    this.kitchenId.set(kid);
    this.api.getKitchen(kid).subscribe({ next: k => this.kitchenName.set(k.brand?.name || k.name) });
  }

  money(v: string | number) { return `$${Number(v).toFixed(2)}`; }

  private payload() {
    return this.lines().map(l => ({
      menu_item_id: l.menu_item_id,
      quantity: l.quantity,
      options: l.options,
      notes: l.notes,
    }));
  }

  refreshQuote(promoCode = this.appliedPromo() || undefined) {
    const kid = this.kitchenId();
    if (!kid) return;
    if (!this.lines().length) {
      this.quote.set(null);
      this.quoteError.set(null);
      this.quoting.set(false);
      return;
    }
    this.quote.set(null);
    this.quoteError.set(null);
    this.quoting.set(true);
    const items = this.payload();
    // switchMap cancels a pending quote request so an old total can never win a race.
    this.quoteChanges.next({ kitchenId: kid, items, promoCode, key: JSON.stringify([kid, items, promoCode]) });
  }

  applyPromo() {
    const code = this.promoCode.trim().toUpperCase();
    if (!code) {
      this.promoMessage.set('Enter a promo code first.');
      this.promoInvalid.set(true);
      return;
    }
    this.appliedPromo.set(code);
    this.promoInvalid.set(false);
    this.promoCode = code;
    this.promoMessage.set(null);
    this.promoInvalid.set(false);
    this.promoBusy.set(true);
    this.refreshQuote(code);
  }

  removePromo() {
    this.appliedPromo.set(null);
    this.promoCode = '';
    this.promoMessage.set('Promotion removed.');
    this.promoInvalid.set(false);
    this.promoBusy.set(false);
    this.refreshQuote(undefined);
  }

  canSubmit(): boolean {
    return !!this.addr.line1.trim() && !!this.addr.city.trim() && !!this.addr.zip.trim()
      && !!this.quote() && !this.quoteError() && !this.quoting() && this.lines().length > 0;
  }

  clearCart() {
    this.cart.clear();
    this.quote.set(null);
    this.quoteError.set(null);
    this.quoting.set(false);
  }

  startNewRestaurant() {
    this.clearCart();
    this.router.navigate(['/restaurants']);
  }

  ngOnDestroy() { this.quoteSub.unsubscribe(); this.quoteChanges.complete(); }

  digitsOnly(v: string, max: number): string {
    return v.replace(/\D/g, '').slice(0, max);
  }

  onCardNumber(v: string) {
    const d = this.digitsOnly(v, 16);
    this.cardNumber = d.replace(/(\d{4})(?=\d)/g, '$1 ');
  }

  onCardExpiry(v: string) {
    const d = this.digitsOnly(v, 4);
    this.cardExpiry = d.length > 2 ? `${d.slice(0, 2)}/${d.slice(2)}` : d;
  }

  private validateCard(): boolean {
    this.cardError.set(null);
    const digits = this.cardNumber.replace(/\D/g, '');
    if (digits.length < 13 || digits.length > 19) {
      this.cardError.set('Enter a valid card number.');
      return false;
    }
    const m = /^(\d{2})\/(\d{2})$/.exec(this.cardExpiry);
    if (!m) {
      this.cardError.set('Enter the expiry as MM/YY.');
      return false;
    }
    const month = Number(m[1]);
    const year = 2000 + Number(m[2]);
    const now = new Date();
    if (month < 1 || month > 12 || year < now.getFullYear() ||
        (year === now.getFullYear() && month < now.getMonth() + 1)) {
      this.cardError.set('Card expiry is invalid or in the past.');
      return false;
    }
    if (this.cardCvc.length < 3) {
      this.cardError.set('Enter the 3–4 digit CVC.');
      return false;
    }
    if (!this.cardName.trim()) {
      this.cardError.set('Enter the name on the card.');
      return false;
    }
    return true;
  }

  placeOrder() {
    const kid = this.kitchenId();
    if (!kid || this.submitting()) return;
    if (!this.validateCard()) return;
    const items = this.payload();
    const address = {
      line1: this.addr.line1.trim(),
      line2: this.addr.line2.trim() || undefined,
      city: this.addr.city.trim(),
      zip: this.addr.zip.trim(),
      instructions: this.addr.instructions.trim() || undefined,
    };
    const body = {
      kitchen_id: kid,
      items,
      delivery_address: address as Record<string, string>,
      delivery_notes: this.notes.trim() || undefined,
    };
    const attemptKey = `ck-checkout:${this.api.customerRef()}`;
    const fingerprint = JSON.stringify(body);
    let saved: { fingerprint: string; key: string } | null = null;
    try { saved = JSON.parse(sessionStorage.getItem(attemptKey) || 'null'); } catch {}
    const idemKey = saved?.fingerprint === fingerprint ? saved.key :
      (globalThis.crypto?.randomUUID?.() ?? `${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}`);
    sessionStorage.setItem(attemptKey, JSON.stringify({ fingerprint, key: idemKey }));
    this.submitting.set(true);
    this.error.set(null);
    this.api.checkout(body, idemKey).subscribe({
      next: result => {
        if ('checkout_url' in result && result.checkout_url) {
          const orderId = result.order.id;
          sessionStorage.removeItem(attemptKey);
          sessionStorage.setItem(`ck-pending-order:${this.api.customerRef()}`, String(orderId));
          window.location.assign(result.checkout_url);
          return;
        }
        const order = 'order' in result ? result.order : result;
        sessionStorage.removeItem(attemptKey);
        this.cart.clear();
        this.router.navigate(['/orders', order.id]);
      },
      error: e => {
        this.error.set(e.error?.error?.message || 'Order failed');
        this.submitting.set(false);
        this.refreshQuote();
      },
    });
  }
}
