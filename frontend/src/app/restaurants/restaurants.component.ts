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
        <p class="eyebrow">GOOD FOOD, DELIVERED</p>
        <h1>Restaurants near you</h1>
        <p class="sub">Browse our kitchens, find a menu, and get your next meal on its way.</p>
      </div>
      <span class="count">{{ filtered().length }} places</span>
    </div>

    <div class="filters">
      <input [(ngModel)]="query" placeholder="Search restaurants, cuisines, or area…" aria-label="Search restaurants" />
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

    @if (loading()) {
      <div class="grid" aria-label="Loading restaurants">
        @for (_ of [1, 2, 3, 4, 5, 6]; track $index) { <div class="skeleton"></div> }
      </div>
    }
    @if (error()) { <div class="notice error"><strong>We couldn't load restaurants.</strong><span>{{ error() }}</span></div> }

    <div class="grid">
      @for (k of filtered(); track k.id) {
        <a class="card" [routerLink]="['/kitchens', k.id]">
          <div class="cover" [class.closed-cover]="!k.is_open">
            <span class="cover-mark">{{ initials(k.brand?.name || k.name) }}</span>
            <span class="badge" [class.closed]="!k.is_open">{{ k.is_open ? 'Open now' : 'Closed' }}</span>
          </div>
          <div class="card-body">
            <div class="title-row"><strong>{{ k.brand?.name || k.name }}</strong><span class="rating">★ <span>New</span></span></div>
            @if (k.brand?.name && k.brand?.name !== k.name) { <div class="muted kitchen-name">{{ k.name }}</div> }
            <div class="muted addr">{{ k.address }}</div>
            <div class="divider"></div>
          <div class="meta">
              <span><b>{{ k.avg_prep_minutes }}–{{ k.avg_prep_minutes + 10 }}</b> min</span>
              <span>Delivery <b>{{ money(k.delivery_fee) }}</b></span>
              <span>Min <b>{{ money(k.min_order_amount) }}</b></span>
            </div>
          </div>
        </a>
      } @empty {
        @if (!loading() && !error()) {
          <div class="empty"><div class="empty-icon">⌕</div><strong>No places found</strong><p>Try changing your search or filters.</p></div>
        }
      }
    </div>
  `,
  styles: [`
    :host { display: block; }
    .head { display: flex; justify-content: space-between; align-items: end; margin: .4rem 0 1.6rem; }
    .eyebrow { color: #b65d36; font-size: .7rem; font-weight: 800; letter-spacing: .17em; margin: 0 0 .65rem; }
    h1 { margin: 0; color: #242820; font-family: Georgia, 'Times New Roman', serif; font-size: clamp(2rem, 4vw, 3rem); font-weight: 500; letter-spacing: -.04em; }
    .sub { color: #77776f; margin: .5rem 0 0; }
    .count { color: #77776f; font-size: .85rem; padding-bottom: .25rem; }
    .filters { display: flex; gap: .65rem; flex-wrap: wrap; margin-bottom: 1.5rem; align-items: center; }
    .filters input { flex: 1; min-width: 240px; padding: .78rem .95rem; border: 1px solid #e2dfd7; border-radius: 12px; font-size: .95rem; background: #fff; color: #282b24; }
    .filters select { padding: .78rem .9rem; border-radius: 12px; border: 1px solid #e2dfd7; background: #fff; color: #45463f; }
    .toggle { display: flex; gap: .5rem; align-items: center; font-size: .9rem; color: #54564d; white-space: nowrap; padding: .7rem .9rem; border: 1px solid #e2dfd7; border-radius: 12px; background: white; }
    .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(275px, 1fr)); gap: 1.15rem; }
    .card { display: block; overflow: hidden; border: 1px solid #e7e3da; border-radius: 16px; background: #fff; text-decoration: none; color: inherit; transition: transform .18s ease, box-shadow .18s ease, border-color .18s ease; }
    .card:hover { border-color: #d4a28a; box-shadow: 0 10px 28px #38271912; transform: translateY(-3px); }
    .cover { height: 148px; display: flex; justify-content: space-between; align-items: flex-start; padding: 1rem; background: radial-gradient(circle at 78% 24%, #f7d7ad 0 9%, transparent 9.5%), radial-gradient(circle at 83% 32%, #c66b43 0 18%, transparent 18.5%), radial-gradient(circle at 76% 36%, #e9aa67 0 28%, transparent 28.5%), linear-gradient(135deg, #e8c7a7, #f0e8d9 55%, #d88a5c); }
    .cover.closed-cover { filter: saturate(.45); }
    .cover-mark { display: grid; place-items: center; width: 43px; height: 43px; border-radius: 50%; background: #fffdf2e8; color: #895239; font-family: Georgia, serif; font-size: .88rem; font-weight: 700; box-shadow: 0 2px 9px #3d25141b; }
    .badge { font-size: .72rem; font-weight: 700; padding: .35rem .58rem; border-radius: 999px; background: #f1f8ed; color: #497342; white-space: nowrap; }
    .badge.closed { background: #f4eee9; color: #8d6757; }
    .card-body { padding: .95rem 1rem 1rem; }
    .title-row { display: flex; justify-content: space-between; gap: .5rem; align-items: center; color: #2d3028; font-size: 1.02rem; }
    .rating { color: #b66c39; font-size: .82rem; white-space: nowrap; }
    .rating span { color: #8a8a80; font-size: .74rem; }
    .muted { color: #828278; font-size: .82rem; }
    .kitchen-name { margin-top: .15rem; }
    .addr { margin-top: .45rem; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .divider { height: 1px; background: #eeece6; margin: .85rem 0 .7rem; }
    .meta { display: flex; justify-content: space-between; gap: .5rem; font-size: .74rem; color: #77776f; flex-wrap: wrap; }
    .meta b { color: #41433b; font-weight: 700; }
    .skeleton { height: 270px; border-radius: 16px; background: linear-gradient(100deg, #edeae3 30%, #f5f3ed 50%, #edeae3 70%); background-size: 200% 100%; animation: shimmer 1.5s infinite; }
    @keyframes shimmer { to { background-position: -200% 0; } }
    .empty { grid-column: 1 / -1; text-align: center; padding: 3rem 1rem; color: #77776f; }
    .empty-icon { font-size: 2rem; color: #bf7852; margin-bottom: .5rem; }
    .empty strong { display: block; color: #32342c; }
    .empty p { margin: .4rem 0; font-size: .9rem; }
    .notice { grid-column: 1 / -1; display: flex; flex-direction: column; gap: .25rem; padding: 1rem; border-radius: 12px; background: #fff7f1; color: #744832; }
    @media (max-width: 600px) { .head { align-items: start; flex-direction: column; gap: .6rem; } .filters input { min-width: 100%; } .filters select { flex: 1; } }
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

  initials(value: string) {
    return value.split(/\s+/).filter(Boolean).slice(0, 2).map(part => part[0]).join('').toUpperCase();
  }
}
