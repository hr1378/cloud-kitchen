import { Injectable, computed, signal } from '@angular/core';
import { CartLine, SelectedOption } from './models';

const STORAGE_KEY = 'ck-cart';

@Injectable({ providedIn: 'root' })
export class CartService {
  private readonly _lines = signal<CartLine[]>(this.load());
  readonly lines = this._lines.asReadonly();
  readonly count = computed(() => this._lines().reduce((n, l) => n + l.quantity, 0));

  private load(): CartLine[] {
    try {
      return JSON.parse(localStorage.getItem(STORAGE_KEY) || '[]');
    } catch {
      return [];
    }
  }

  private save() {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(this._lines()));
  }

  add(line: Omit<CartLine, 'quantity'> & { quantity?: number }) {
    const qty = line.quantity ?? 1;
    const key = this.keyOf(line.menu_item_id, line.options);
    this._lines.update(lines => {
      const existing = lines.find(l => this.keyOf(l.menu_item_id, l.options) === key);
      if (existing) {
        return lines.map(l => l === existing ? { ...l, quantity: l.quantity + qty } : l);
      }
      return [...lines, { ...line, quantity: qty }];
    });
    this.save();
  }

  setQty(index: number, qty: number) {
    if (qty <= 0) return this.remove(index);
    this._lines.update(lines => lines.map((l, i) => i === index ? { ...l, quantity: qty } : l));
    this.save();
  }

  remove(index: number) {
    this._lines.update(lines => lines.filter((_, i) => i !== index));
    this.save();
  }

  clear() {
    this._lines.set([]);
    this.save();
  }

  /** Kitchen id is implied by the menu being browsed; cart is single-kitchen. */
  private keyOf(itemId: number, options: SelectedOption[]): string {
    const opts = [...options].sort((a, b) => a.option_id - b.option_id).map(o => o.option_id).join(',');
    return `${itemId}:${opts}`;
  }
}
