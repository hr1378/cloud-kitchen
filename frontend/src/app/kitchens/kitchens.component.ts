import { Component, inject, signal, OnInit } from '@angular/core';
import { CommonModule } from '@angular/common';
import { RouterLink } from '@angular/router';
import { ApiService } from '../core/api.service';
import { Kitchen } from '../core/models';

@Component({
  selector: 'app-kitchens',
  imports: [CommonModule, RouterLink],
  template: `
    <h1>Cloud Kitchen</h1>
    <p class="sub">Order from kitchens near you</p>

    @if (loading()) { <p>Loading kitchens…</p> }
    @if (error()) { <p class="error">{{ error() }}</p> }

    <div class="grid">
      @for (k of kitchens(); track k.id) {
        <a class="card" [routerLink]="['/kitchens', k.id]">
          <div class="card-head">
            <strong>{{ k.name }}</strong>
            <span class="badge" [class.closed]="!k.is_open">{{ k.is_open ? 'Open' : 'Closed' }}</span>
          </div>
          <div class="muted">{{ k.brand?.name }}</div>
          <div class="muted">{{ k.address }}</div>
          <div class="meta">
            <span>~{{ k.avg_prep_minutes }} min</span>
            <span>Delivery {{ money(k.delivery_fee) }}</span>
            <span>Min {{ money(k.min_order_amount) }}</span>
          </div>
        </a>
      }
    </div>
  `,
  styles: [`
    .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(280px, 1fr)); gap: 1rem; }
    .card { display: block; border: 1px solid #ddd; border-radius: 10px; padding: 1rem; text-decoration: none; color: inherit; }
    .card:hover { border-color: #e8590c; }
    .card-head { display: flex; justify-content: space-between; align-items: center; }
    .badge { font-size: .75rem; padding: .15rem .5rem; border-radius: 999px; background: #d3f9d8; color: #2b8a3e; }
    .badge.closed { background: #ffe3e3; color: #c92a2a; }
    .muted { color: #868e96; font-size: .875rem; }
    .meta { display: flex; gap: 1rem; margin-top: .75rem; font-size: .85rem; color: #495057; }
  `],
})
export class KitchensComponent implements OnInit {
  private api = inject(ApiService);
  kitchens = signal<Kitchen[]>([]);
  loading = signal(true);
  error = signal<string | null>(null);

  ngOnInit() {
    this.api.listKitchens().subscribe({
      next: r => { this.kitchens.set(r.kitchens); this.loading.set(false); },
      error: () => { this.error.set('Could not load kitchens'); this.loading.set(false); },
    });
  }

  money(v: string) { return `$${Number(v).toFixed(2)}`; }
}
