import { Component, inject, signal, OnInit, computed } from '@angular/core';
import { CommonModule } from '@angular/common';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { AuthService } from '../core/auth.service';
import { ApiService } from '../core/api.service';
import { API_ORIGIN } from '../core/config';
import { CartService } from '../core/cart.service';
import { Kitchen, MenuItem, MenuOption, OptionGroup, SelectedOption } from '../core/models';

interface DraftSelection {
  item: MenuItem;
  qty: number;
  // groupId -> set of option ids
  picks: Record<number, number[]>;
}

@Component({
  selector: 'app-menu',
  imports: [CommonModule, RouterLink],
  template: `
    @if (kitchen(); as k) {
      <a class="back" routerLink="/restaurants">← All restaurants</a>
      <div class="head">
        <div>
          <h1>{{ k.name }}</h1>
          <div class="muted">{{ k.brand?.name }} · {{ k.address }} · ~{{ k.avg_prep_minutes }} min ·
            delivery {{ money(k.delivery_fee) }} · min {{ money(k.min_order_amount) }}</div>
        </div>
        <span class="badge" [class.closed]="!k.is_open">{{ k.is_open ? 'Open' : 'Closed' }}</span>
      </div>

      @if (!k.is_open) { <p class="error">This kitchen is currently closed.</p> }

      @for (cat of k.categories ?? []; track cat.id) {
        <h2>{{ cat.name }}</h2>
        <div class="items">
          @for (item of cat.items; track item.id) {
            <button class="item" (click)="openItem(item)" [disabled]="!k.is_open || item.is_available === false" [attr.aria-label]="'Customize ' + item.name + ', ' + money(item.price)">
              @if (item.image_url) {
                <img class="thumb" [src]="imgUrl(item.image_url)" [alt]="item.name" loading="lazy" />
              }
              <div class="item-info">
                <strong>{{ item.name }}</strong>
                @if (item.description) { <div class="muted">{{ item.description }}</div> }
                @if (item.option_groups.length) { <div class="muted small">Customizable</div> }
              </div>
              <span class="price">{{ item.is_available === false ? 'Sold out' : money(item.price) }}</span>
            </button>
          }
        </div>
      }

      @if (cartCount() > 0 && auth.user()?.role === 'customer') {
        <a class="cart-bar" routerLink="/cart"><span>{{ cartCount() }} {{ cartCount() === 1 ? 'item' : 'items' }}</span><strong>View cart →</strong></a>
      }
      @if (cartCount() > 0 && auth.user()?.role !== 'customer') {
        <a class="cart-bar" [routerLink]="['/login']" [queryParams]="{ returnUrl: '/cart' }"><span>{{ cartCount() }} {{ cartCount() === 1 ? 'item' : 'items' }}</span><strong>Sign in to save →</strong></a>
      }
      @if (cartError()) { <div class="cart-error" role="alert">{{ cartError() }}</div> }
    } @else if (loading()) {
      <p>Loading menu…</p>
    } @else {
      <p class="error">Kitchen not found.</p>
    }

    @if (draft(); as d) {
      <div class="overlay" (click)="closeDraft()">
        <div class="dialog" (click)="$event.stopPropagation()">
          <h3>{{ d.item.name }}</h3>
          <div class="muted">{{ money(d.item.price) }}</div>

          @for (g of d.item.option_groups; track g.id) {
            <fieldset>
              <legend>{{ g.name }}
                <span class="muted">
                  ({{ g.min_select === g.max_select ? g.min_select : g.min_select + '–' + g.max_select }})
                </span>
              </legend>
              @for (o of g.options; track o.id) {
                <label class="opt" [class.picked]="isPicked(g.id, o.id)">
                  <input type="checkbox"
                         [disabled]="!isPicked(g.id, o.id) && isFull(g)"
                         [checked]="isPicked(g.id, o.id)"
                         (change)="toggleOption(g, o.id)" />
                  <span>{{ o.name }}</span>
                  @if (Number(o.price_delta) > 0) { <span class="muted">+{{ money(o.price_delta) }}</span> }
                </label>
              }
            </fieldset>
          }

          <div class="qty-row">
            <label>Qty
              <input type="number" min="1" max="50" [value]="d.qty" (change)="setQty($event)" />
            </label>
            <strong>{{ money(unitPrice(d)) }}</strong>
          </div>

          <div class="dialog-actions">
            <button (click)="closeDraft()">Cancel</button>
            <button class="primary" (click)="addToCart(d)" [disabled]="!validDraft(d)">Add to cart</button>
          </div>
        </div>
      </div>
    }
  `,
  styles: [`
    .back { display: inline-block; margin-bottom: 1rem; color: #985139; text-decoration: none; font-size: .88rem; }
    .head { display: flex; justify-content: space-between; align-items: flex-start; gap: 1rem; }
    .badge { font-size: .75rem; padding: .2rem .6rem; border-radius: 999px; background: #d3f9d8; color: #2b8a3e; white-space: nowrap; }
    .badge.closed { background: #ffe3e3; color: #c92a2a; }
    .muted { color: #868e96; font-size: .875rem; }
    .small { font-size: .78rem; }
    .items { display: grid; grid-template-columns: repeat(auto-fill, minmax(320px, 1fr)); gap: .75rem; }
    .item { display: flex; gap: .9rem; align-items: center; text-align: left;
      border: 1px solid #e9ecef; border-radius: 10px; padding: .7rem; background: #fff; cursor: pointer; }
    .thumb { width: 72px; height: 72px; border-radius: 8px; object-fit: cover; flex-shrink: 0; background: #f1f3f5; }
    .item-info { flex: 1; min-width: 0; }
    .item:hover { border-color: #e8590c; }
    .item:disabled { opacity: .5; cursor: default; }
    .price { font-weight: 600; white-space: nowrap; }
    .cart-bar { position: fixed; bottom: 1rem; left: 50%; transform: translateX(-50%); display: flex; justify-content: space-between; gap: 2rem; min-width: min(420px, calc(100vw - 2rem)); background: #344e41; color: #fff;
      padding: .9rem 1.1rem; border-radius: 12px; text-decoration: none; font-weight: 600; box-shadow: 0 8px 28px rgba(0,0,0,.2); }
    .cart-error { position: fixed; z-index: 11; bottom: 5rem; left: 50%; transform: translateX(-50%); background: #fff3ed; color: #923d22; border: 1px solid #e9c3b1; border-radius: 10px; padding: .7rem 1rem; width: min(440px, calc(100vw - 2rem)); box-shadow: 0 6px 20px #0002; }
    .overlay { position: fixed; inset: 0; background: rgba(0,0,0,.4); display: flex; align-items: center; justify-content: center; z-index: 10; }
    .dialog { background: #fff; border-radius: 12px; padding: 1.5rem; width: min(480px, 92vw); max-height: 85vh; overflow: auto; }
    fieldset { border: 1px solid #e9ecef; border-radius: 8px; margin: .75rem 0; }
    legend { font-size: .9rem; padding: 0 .4rem; }
    .opt { display: flex; gap: .6rem; align-items: center; padding: .35rem .2rem; cursor: pointer; }
    .opt.picked { font-weight: 600; }
    .qty-row { display: flex; justify-content: space-between; align-items: center; margin: 1rem 0; }
    .qty-row input { width: 4rem; padding: .3rem; }
    .dialog-actions { display: flex; justify-content: flex-end; gap: .75rem; }
    button.primary { background: #e8590c; color: #fff; border: 0; border-radius: 8px; padding: .6rem 1.2rem; cursor: pointer; }
    button.primary:disabled { opacity: .5; cursor: default; }
    button { border: 1px solid #dee2e6; background: #fff; border-radius: 8px; padding: .55rem 1rem; cursor: pointer; }
  `],
})
export class MenuComponent implements OnInit {
  private route = inject(ActivatedRoute);
  private api = inject(ApiService);
  private cart = inject(CartService);
  auth = inject(AuthService);

  kitchen = signal<Kitchen | null>(null);
  loading = signal(true);
  draft = signal<DraftSelection | null>(null);
  cartError = signal<string | null>(null);
  cartCount = this.cart.count;
  protected readonly Number = Number;

  ngOnInit() {
    const id = Number(this.route.snapshot.paramMap.get('id'));
    this.api.getKitchen(id).subscribe({
      next: k => { this.kitchen.set(k); this.loading.set(false); sessionStorage.setItem('ck-kitchen-id', String(k.id)); },
      error: () => this.loading.set(false),
    });
  }

  money(v: string | number) { return `$${Number(v).toFixed(2)}`; }

  imgUrl(path: string): string {
    // Absolute paths (/static/...) are served by the Flask API
    return path.startsWith('http') ? path : `${API_ORIGIN}${path}`;
  }

  openItem(item: MenuItem) {
    const picks: Record<number, number[]> = {};
    for (const g of item.option_groups) {
      picks[g.id] = g.min_select > 0 && g.options.length ? [g.options[0].id] : [];
    }
    this.draft.set({ item, qty: 1, picks });
  }

  closeDraft() { this.draft.set(null); }

  isPicked(groupId: number, optionId: number): boolean {
    return this.draft()?.picks[groupId]?.includes(optionId) ?? false;
  }

  isFull(g: OptionGroup): boolean {
    const d = this.draft();
    if (!d) return false;
    return (d.picks[g.id]?.length ?? 0) >= g.max_select;
  }

  toggleOption(g: OptionGroup, optionId: number) {
    const d = this.draft();
    if (!d) return;
    const picks = { ...d.picks };
    const current = [...(picks[g.id] ?? [])];
    const idx = current.indexOf(optionId);
    if (idx >= 0) {
      if (current.length <= g.min_select) return; // can't go below min
      current.splice(idx, 1);
    } else {
      if (g.max_select === 1) {
        current.length = 0; // single-select group: replace
      } else if (current.length >= g.max_select) {
        return;
      }
      current.push(optionId);
    }
    picks[g.id] = current;
    this.draft.set({ ...d, picks });
  }

  setQty(ev: Event) {
    const d = this.draft();
    if (!d) return;
    const qty = Math.max(1, Math.min(50, Number((ev.target as HTMLInputElement).value) || 1));
    this.draft.set({ ...d, qty });
  }

  unitPrice(d: DraftSelection): number {
    let p = Number(d.item.price);
    for (const g of d.item.option_groups) {
      for (const oid of d.picks[g.id] ?? []) {
        const opt = g.options.find(o => o.id === oid) as MenuOption | undefined;
        if (opt) p += Number(opt.price_delta);
      }
    }
    return p;
  }

  validDraft(d: DraftSelection): boolean {
    return d.item.option_groups.every(g => {
      const n = d.picks[g.id]?.length ?? 0;
      return n >= g.min_select && n <= g.max_select;
    });
  }

  addToCart(d: DraftSelection) {
    const k = this.kitchen();
    if (!k || !this.validDraft(d)) return;
    const options: SelectedOption[] = [];
    const labels: string[] = [];
    for (const g of d.item.option_groups) {
      for (const oid of d.picks[g.id] ?? []) {
        const opt = g.options.find(o => o.id === oid) as MenuOption | undefined;
        if (opt) {
          options.push({ group_id: g.id, option_id: oid });
          labels.push(opt.name);
        }
      }
    }
    const added = this.cart.add({
      menu_item_id: d.item.id,
      name: d.item.name,
      unit_price: this.unitPrice(d).toFixed(2),
      quantity: d.qty,
      options,
      options_label: labels.join(', '),
      }, k.id);
    if (!added) {
      this.cartError.set('Your cart has items from another restaurant. Clear it before starting a new order.');
      setTimeout(() => this.cartError.set(null), 4500);
      return;
    }
    this.closeDraft();
  }
}
