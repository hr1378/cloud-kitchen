import { Component, inject, signal } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { RouterLink, ActivatedRoute } from '@angular/router';
import { ApiService } from '../core/api.service';
import { API_ORIGIN } from '../core/config';
import { Kitchen } from '../core/models';

interface SearchItem {
  id: number; name: string; description?: string; price: string;
  image_url?: string; kitchen_id: number; dietary_tags?: string[];
}

@Component({
  selector: 'app-search',
  imports: [CommonModule, FormsModule, RouterLink],
  template: `
    <h1>Search</h1>
    <div class="bar">
      <input [(ngModel)]="q" (keyup.enter)="run()" placeholder="Dish, cuisine, restaurant…" />
      <select [(ngModel)]="diet">
        <option value="">Any diet</option>
        <option value="vegetarian">Vegetarian</option>
        <option value="vegan">Vegan</option>
        <option value="gluten-free">Gluten-free</option>
        <option value="spicy">Spicy</option>
      </select>
      <button (click)="run()">Search</button>
    </div>

    @if (loading()) { <p>Searching…</p> }

    @if (items().length) {
      <h2>Menu items</h2>
      <div class="grid">
        @for (i of items(); track i.id) {
          <a class="card" [routerLink]="['/kitchens', i.kitchen_id]">
            @if (i.image_url) { <img class="thumb" [src]="img(i.image_url)" alt="" /> }
            <div>
              <strong>{{ i.name }}</strong>
              <div class="muted">{{ i.description }}</div>
              <div class="muted">{{ money(i.price) }}
                @if (i.dietary_tags?.length) { · {{ i.dietary_tags!.join(', ') }} }
              </div>
            </div>
          </a>
        }
      </div>
    }

    @if (kitchens().length) {
      <h2>Restaurants</h2>
      <div class="grid">
        @for (k of kitchens(); track k.id) {
          <a class="card" [routerLink]="['/kitchens', k.id]">
            <strong>{{ k.name }}</strong>
            <div class="muted">{{ k.brand?.name }} · {{ k.address }}</div>
          </a>
        }
      </div>
    }

    @if (searched() && !items().length && !kitchens().length) {
      <p class="muted">No results for "{{ q }}".</p>
    }
  `,
  styles: [`
    .bar { display: flex; gap: .5rem; margin-bottom: 1.5rem; }
    .bar input { flex: 1; padding: .6rem .8rem; border: 1px solid #ddd; border-radius: 8px; font-size: 1rem; }
    .bar select, .bar button { padding: .6rem .8rem; border-radius: 8px; border: 1px solid #ddd; }
    .bar button { background: #e8590c; color: #fff; border: none; cursor: pointer; }
    .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(280px, 1fr)); gap: 1rem; }
    .card { display: flex; gap: .75rem; border: 1px solid #ddd; border-radius: 10px; padding: .75rem; text-decoration: none; color: inherit; }
    .card:hover { border-color: #e8590c; }
    .thumb { width: 64px; height: 64px; border-radius: 8px; object-fit: cover; }
    .muted { color: #868e96; font-size: .85rem; }
  `],
})
export class SearchComponent {
  private api = inject(ApiService);
  private route = inject(ActivatedRoute);
  q = '';
  diet = '';
  items = signal<SearchItem[]>([]);
  kitchens = signal<Kitchen[]>([]);
  loading = signal(false);
  searched = signal(false);

  constructor() {
    this.route.queryParamMap.subscribe(p => {
      this.q = p.get('q') ?? '';
      if (this.q) this.run();
    });
  }

  run() {
    if (!this.q.trim()) return;
    this.loading.set(true);
    this.api.search(this.q.trim(), { diet: this.diet || undefined }).subscribe({
      next: r => {
        this.items.set(r.items ?? []);
        this.kitchens.set(r.kitchens ?? []);
        this.loading.set(false);
        this.searched.set(true);
      },
      error: () => this.loading.set(false),
    });
  }

  img(url?: string) { return url?.startsWith('/') ? `${API_ORIGIN}${url}` : url; }
  money(v: string) { return `$${Number(v).toFixed(2)}`; }
}
