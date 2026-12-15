import { Component, inject, signal, computed, OnInit } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { ApiService } from '../core/api.service';
import { Kitchen } from '../core/models';

type SortKey = 'name' | 'prep' | 'fee';

@Component({
  selector: 'app-restaurants',
  imports: [CommonModule, FormsModule, RouterLink],
  template: `
    <div class="head">
      <div>
        <h1>Restaurants</h1>
        <p class="sub">{{ filtered().length }} of {{ all().length }} restaurants</p>
      </div>
    </div>

    <div class="filters">
      <input [(ngModel)]="query" placeholder="Filter by name, brand, or address…" />
      <select [(ngModel)]="brand">
        <option value="">All brands</option>
        @for (b of brands(); track b) { <option [value]="b">{{ b }}</option> }
      </select>
      <label class="toggle">
        <input type="checkbox" [(ngModel)]="openOnly" /> Open now
      </label>
      <select [(ngModel)]="sort">
        <option value="name">Name (A–Z)</option>
        <option value="prep">Fastest prep</option>
        <option value="fee">Lowest delivery fee</option>
      </select>
    </div>

    @if (loading()) { <p>Loading restaurants…</p> }
    @if (error()) { <p class="error">{{ error() }}</p> }

    <div class="grid">
      @for (k of filtered(); track k.id) {
        <a class="card" [routerLink]="['/kitchens', k.id]">
          <div class="card-head">
            <strong>{{ k.name }}</strong>
            <span class="badge" [class.closed]="!k.is_open">{{ k.is_open ? 'Open' : 'Closed' }}</span>
          </div>
          <div class="muted">{{ k.brand?.name }}</div>
          <div class="muted addr">{{ k.address }}</div>
          <div class="meta">
            <span>~{{ k.avg_prep_minutes }} min</span>
            <span>Delivery {{ money(k.delivery_fee) }}</span>
            <span>Min {{ money(k.min_order_amount) }}</span>
          </div>
        </a>
      } @empty {
        @if (!loading()) { <p class="muted">No restaurants match your filters.</p> }
      }
    </div>
  `,
  styles: [`
    .head { display: flex; justify-content: space-between; align-items: baseline; }
    .sub { color: #868e96; margin: .25rem 0 1rem; }
    .filters { display: flex; gap: .5rem; flex-wrap: wrap; margin-bottom: 1.25rem; align-items: center; }
    .filters input { flex: 1; min-width: 220px; padding: .6rem .8rem; border: 1px solid #ddd; border-radius: 8px; font-size: 1rem; }
    .filters select { padding: .6rem .8rem; border-radius: 8px; border: 1px solid #ddd; }
    .toggle { display: flex; gap: .4rem; align-items: center; font-size: .9rem; color: #495057; white-space: nowrap; }
    .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(280px, 1fr)); gap: 1rem; }
    .card { display: block; border: 1px solid #ddd; border-radius: 10px; padding: 1rem; text-decoration: none; color: inherit; }
    .card:hover { border-color: #e8590c; }
    .card-head { display: flex; justify-content: space-between; align-items: center; gap: .5rem; }
    .badge { font-size: .75rem; padding: .15rem .5rem; border-radius: 999px; background: #d3f9d8; color: #2b8a3e; white-space: nowrap; }
    .badge.closed { background: #ffe3e3; color: #c92a2a; }
    .muted { color: #868e96; font-size: .875rem; }
    .addr { margin-top: .15rem; }
    .meta { display: flex; gap: 1rem; margin-top: .75rem; font-size: .85rem; color: #495057; flex-wrap: wrap; }
  `],
})
export class RestaurantsComponent implements OnInit {
  private api = inject(ApiService);

  all = signal<Kitchen[]>([]);
  loading = signal(true);
  error = signal<string | null>(null);

  query = '';
  brand = '';
  openOnly = false;
  sort: SortKey = 'name';

  brands = computed(() =>
    [...new Set(this.all().map(k => k.brand?.name).filter((b): b is string => !!b))].sort()
  );

  filtered = computed(() => {
    const q = this.query.trim().toLowerCase();
    let list = this.all().filter(k => {
      if (this.openOnly && !k.is_open) return false;
      if (this.brand && k.brand?.name !== this.brand) return false;
      if (q && ![k.name, k.brand?.name, k.address].some(s => s?.toLowerCase().includes(q))) return false;
      return true;
    });
    list = [...list].sort((a, b) => {
      if (this.sort === 'prep') return a.avg_prep_minutes - b.avg_prep_minutes;
      if (this.sort === 'fee') return Number(a.delivery_fee) - Number(b.delivery_fee);
      return a.name.localeCompare(b.name);
    });
    return list;
  });

  ngOnInit() {
    this.api.listKitchens().subscribe({
      next: r => { this.all.set(r.kitchens); this.loading.set(false); },
      error: () => { this.error.set('Could not load restaurants'); this.loading.set(false); },
    });
  }

  money(v: string) { return `$${Number(v).toFixed(2)}`; }
}
