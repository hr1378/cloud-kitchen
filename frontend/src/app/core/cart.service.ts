import { Injectable, computed, signal } from '@angular/core';
import { ApiService } from './api.service';
import { AuthService } from './auth.service';
import { Subscription, debounceTime, Subject, catchError, map, of, switchMap } from 'rxjs';
import { CartLine, SelectedOption } from './models';

const STORAGE_KEY = 'ck-cart';
const KITCHEN_KEY = 'ck-cart-kitchen';
const CART_OWNER_KEY = 'ck-cart-owner';

interface CartSaveRequest {
  userId: number;
  token: string | null;
  cart: { kitchen_id: number | null; items: CartLine[] };
}

@Injectable({ providedIn: 'root' })
export class CartService {
  private readonly _lines = signal<CartLine[]>([]);
  readonly lines = this._lines.asReadonly();
  readonly count = computed(() => this._lines().reduce((n, l) => n + l.quantity, 0));
  readonly kitchenId = signal<number | null>(null);
  readonly loading = signal(false);
  readonly syncError = signal<string | null>(null);
  readonly syncPending = signal(false);
  private syncChanges = new Subject<CartSaveRequest>();
  private syncSub: Subscription;
  private hydrationVersion = 0;

  constructor(private api: ApiService, private auth: AuthService) {
    this.syncSub = this.syncChanges.pipe(
      debounceTime(120),
      // Keep failures inside the stream. An RxJS error otherwise permanently
      // unsubscribes the save pipeline, so every later retry silently fails.
      switchMap(request => this.api.saveCart(request.cart, request.token).pipe(
        map(cart => ({ cart, userId: request.userId } as const)),
        catchError(error => of({ error, userId: request.userId } as const)),
      )),
    ).subscribe({
      next: result => {
        if (this.auth.user()?.id !== result.userId) return;
        if ('error' in result) {
          this.syncPending.set(false);
          this.syncError.set(this.cartErrorMessage(result.error));
          return;
        }
        const userId = result.userId;
        const cart = result.cart;
        this._lines.set(cart.items as CartLine[]);
        this.kitchenId.set(cart.kitchen_id);
        this.writeLocal(userId, cart.items as CartLine[], cart.kitchen_id);
        this.syncPending.set(false);
        this.syncError.set(null);
      },
      error: () => { this.syncPending.set(false); this.syncError.set('Your cart could not sync. Check your connection and retry.'); },
    });
    this.auth.authChanges.subscribe(user => {
      this._lines.set([]);
      this.kitchenId.set(null);
      this.syncError.set(null);
      this.syncPending.set(false);
      this.loading.set(false);
      this.hydrationVersion++;
      if (user?.role === 'customer') {
        this._lines.set(this.legacyLoad(user.id));
        this.kitchenId.set(this.localKitchen(user.id));
        this.hydrate();
      }
    });
    if (this.auth.isLoggedIn() && this.auth.user()?.role === 'customer') this.hydrate();
  }

  private cartStorageKey(userId: number): string { return `${STORAGE_KEY}:user:${userId}`; }
  private kitchenStorageKey(userId: number): string { return `${KITCHEN_KEY}:user:${userId}`; }

  private readLines(key: string): CartLine[] {
    try {
      const value: unknown = JSON.parse(localStorage.getItem(key) || '[]');
      if (!Array.isArray(value)) return [];
      return value.filter((line): line is CartLine => !!line
        && Number.isInteger(line.menu_item_id) && line.menu_item_id > 0
        && typeof line.name === 'string'
        && Number.isFinite(Number(line.unit_price)) && Number(line.unit_price) >= 0
        && Number.isInteger(line.quantity) && line.quantity > 0
        && Array.isArray(line.options));
    } catch {
      return [];
    }
  }

  private legacyLoad(userId: number): CartLine[] {
    const scopedKey = this.cartStorageKey(userId);
    if (localStorage.getItem(scopedKey) !== null) return this.readLines(scopedKey);

    // One-time migration for older builds that used a single browser-wide cart.
    // Once claimed by a customer, remove the shared key so another account
    // cannot inherit it on this browser.
    const owner = localStorage.getItem(CART_OWNER_KEY);
    if (owner && owner !== String(userId)) return [];
    const legacy = this.readLines(STORAGE_KEY);
    if (legacy.length) {
      localStorage.setItem(scopedKey, JSON.stringify(legacy));
      const oldKitchen = localStorage.getItem(KITCHEN_KEY);
      if (oldKitchen) localStorage.setItem(this.kitchenStorageKey(userId), oldKitchen);
    }
    localStorage.removeItem(STORAGE_KEY);
    localStorage.removeItem(KITCHEN_KEY);
    localStorage.removeItem(CART_OWNER_KEY);
    return legacy;
  }

  private localKitchen(userId: number): number | null {
    return Number(localStorage.getItem(this.kitchenStorageKey(userId))) || null;
  }

  private writeLocal(userId: number, items: CartLine[], kitchenId: number | null) {
    try {
      localStorage.setItem(this.cartStorageKey(userId), JSON.stringify(items));
      if (kitchenId) localStorage.setItem(this.kitchenStorageKey(userId), String(kitchenId));
      else localStorage.removeItem(this.kitchenStorageKey(userId));
    } catch { /* Redis remains the server source of truth. */ }
  }

  private queueSync() {
    const user = this.auth.user();
    if (!user || user.role !== 'customer') return;
    this.syncChanges.next({
      userId: user.id,
      token: this.auth.token,
      cart: { kitchen_id: this.kitchenId(), items: this._lines() },
    });
  }

  hydrate() {
    const user = this.auth.user();
    const token = this.auth.token;
    if (!user || user.role !== 'customer') return;
    if (this.loading()) return;
    const userId = user.id;
    const version = ++this.hydrationVersion;
    this.syncError.set(null);
    this.loading.set(true);
    this.api.getCart(token).subscribe({
      next: cart => {
        if (version !== this.hydrationVersion || this.auth.user()?.id !== userId) return;
        this.syncError.set(null);
        const serverItems = cart.items as CartLine[];
        if (serverItems.length) {
          this._lines.set(serverItems);
          this.kitchenId.set(cart.kitchen_id);
          this.writeLocal(userId, serverItems, cart.kitchen_id);
        } else {
          const userId = this.auth.user()?.id;
          const legacy = userId ? this.legacyLoad(userId) : [];
          const oldKitchen = userId ? this.localKitchen(userId) : null;
          if (legacy.length) {
            this._lines.set(legacy);
            this.kitchenId.set(oldKitchen);
            // The backend can recover a missing legacy kitchen id from the
            // menu item records, then return the canonical saved cart.
            this.queueSync();
          }
        }
        this.loading.set(false);
      },
      error: error => {
        if (version !== this.hydrationVersion || this.auth.user()?.id !== userId) return;
        this.loading.set(false);
        this.syncError.set(this.cartErrorMessage(error));
      },
    });
  }

  private cartErrorMessage(error: any): string {
    const status = Number(error?.status || error?.error?.status);
    const message = error?.error?.error?.message || error?.error?.message;
    if (status === 404) {
      return message || 'Cart API route not found (HTTP 404). Check that the frontend is using the current backend API host and that the backend has been redeployed.';
    }
    if (status === 401 || status === 403) return message || 'Please sign in again to access your cart.';
    if (status === 409) return message || 'An item in your saved cart is no longer available. Remove it and try again.';
    if (status === 0 || status >= 500) return 'Cart is temporarily unavailable. Please check your connection and retry.';
    return message || 'Your cart could not be saved. Please review it and retry.';
  }

  private save() {
    const user = this.auth.user();
    if (user?.role === 'customer') {
      this.writeLocal(user.id, this._lines(), this.kitchenId());
      this.syncError.set(null);
      this.syncPending.set(true);
      this.queueSync();
    } else {
      try {
        localStorage.setItem(STORAGE_KEY, JSON.stringify(this._lines()));
        if (this.kitchenId()) localStorage.setItem(KITCHEN_KEY, String(this.kitchenId()));
        else localStorage.removeItem(KITCHEN_KEY);
        localStorage.removeItem(CART_OWNER_KEY);
      } catch { /* Browser storage is optional. */ }
    }
  }

  add(line: Omit<CartLine, 'quantity'> & { quantity?: number }, kitchenId: number): boolean {
    if (this.kitchenId() !== null && this.kitchenId() !== kitchenId) return false;
    if (!Number.isInteger(kitchenId) || kitchenId < 1) return false;
    const qty = Math.max(1, Math.min(50, Math.floor(line.quantity ?? 1)));
    this.kitchenId.set(kitchenId);
    const user = this.auth.user();
    try {
      if (user?.role === 'customer') localStorage.setItem(this.kitchenStorageKey(user.id), String(kitchenId));
      else localStorage.setItem(KITCHEN_KEY, String(kitchenId));
    } catch {}
    const key = this.keyOf(line.menu_item_id, line.options);
    this._lines.update(lines => {
      const existing = lines.find(l => this.keyOf(l.menu_item_id, l.options) === key);
      if (existing) {
        return lines.map(l => l === existing ? { ...l, quantity: Math.min(50, l.quantity + qty) } : l);
      }
      return [...lines, { ...line, quantity: qty }];
    });
    this.save();
    return true;
  }

  setQty(index: number, qty: number) {
    if (qty <= 0) return this.remove(index);
    const safeQty = Math.max(1, Math.min(50, Math.floor(qty)));
    this._lines.update(lines => lines.map((l, i) => i === index ? { ...l, quantity: safeQty } : l));
    this.save();
  }

  remove(index: number) {
    this._lines.update(lines => lines.filter((_, i) => i !== index));
    if (!this._lines().length) {
      this.kitchenId.set(null);
      const user = this.auth.user();
      localStorage.removeItem(user?.role === 'customer' ? this.kitchenStorageKey(user.id) : KITCHEN_KEY);
    }
    this.save();
  }

  clearLine(index: number) { this.remove(index); }

  retrySync() {
    if (!this.auth.isLoggedIn() || this.auth.user()?.role !== 'customer') return;
    this.syncError.set(null);
    this.syncPending.set(true);
    this.queueSync();
  }

  destroy() { this.syncSub.unsubscribe(); this.syncChanges.complete(); }

  clear() {
    this._lines.set([]);
    this.kitchenId.set(null);
    const user = this.auth.user();
    localStorage.removeItem(user?.role === 'customer' ? this.kitchenStorageKey(user.id) : KITCHEN_KEY);
    this.save();
  }

  /** Kitchen id is implied by the menu being browsed; cart is single-kitchen. */
  private keyOf(itemId: number, options: SelectedOption[]): string {
    const opts = [...options].sort((a, b) => a.option_id - b.option_id).map(o => o.option_id).join(',');
    return `${itemId}:${opts}`;
  }
}
