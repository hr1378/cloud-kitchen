import { Component, inject, signal, OnInit } from '@angular/core';
import { CommonModule } from '@angular/common';
import { RouterLink } from '@angular/router';
import { ApiService } from '../core/api.service';
import { AuthService } from '../core/auth.service';

const NEXT: Record<string, string> = {
  UNASSIGNED: 'ASSIGNED', ASSIGNED: 'PICKED_UP', PICKED_UP: 'DELIVERED',
};

@Component({
  selector: 'app-partner',
  imports: [CommonModule, RouterLink],
  template: `
    <h1>Delivery Partner</h1>
    @if (!auth.isLoggedIn()) {
      <p>Sign in as a delivery partner to see your deliveries. <a routerLink="/login">Sign in</a></p>
    } @else {
      <h2>Available</h2>
      @if (unassigned().length === 0) { <p class="muted">No unassigned deliveries.</p> }
      @for (d of unassigned(); track d.id) {
        <div class="card">
          <div><strong>Order #{{ d.order_number }}</strong> · {{ d.items?.length ?? 0 }} items</div>
          <div class="muted">{{ d.pickup?.address }} → {{ d.dropoff?.address }}</div>
          <button (click)="claim(d.id)">Claim</button>
        </div>
      }

      <h2>My deliveries</h2>
      @if (activeMine().length === 0) { <p class="muted">Nothing assigned yet.</p> }
      @for (d of activeMine(); track d.id) {
        <div class="card">
          <div><strong>Order #{{ d.order_number }}</strong> — {{ d.status }}</div>
          <div class="muted">{{ d.pickup?.address }} → {{ d.dropoff?.address }}</div>
          @if (d.status !== 'DELIVERED' && d.status !== 'CANCELLED') {
            <button (click)="advance(d)">{{ NEXT[d.status] ?? 'Update' }}</button>
          }
        </div>
      }

      @if (doneMine().length) {
        <h2>Completed</h2>
        @for (d of doneMine(); track d.id) {
          <div class="card done">
            <div><strong>Order #{{ d.order_number }}</strong> — {{ d.status }}</div>
            <div class="muted">{{ d.pickup?.address }} → {{ d.dropoff?.address }}</div>
          </div>
        }
      }
    }
  `,
  styles: [`
    .card { border: 1px solid #ddd; border-radius: 10px; padding: 1rem; margin-bottom: .75rem; }
    .muted { color: #868e96; font-size: .85rem; }
    .card.done { opacity: .65; }
    button { margin-top: .5rem; padding: .4rem .9rem; border: none; border-radius: 6px; background: #e8590c; color: #fff; cursor: pointer; }
  `],
})
export class PartnerComponent implements OnInit {
  api = inject(ApiService);
  auth = inject(AuthService);
  unassigned = signal<any[]>([]);
  mine = signal<any[]>([]);
  activeMine = signal<any[]>([]);
  doneMine = signal<any[]>([]);
  readonly NEXT = NEXT;

  ngOnInit() { if (this.auth.isLoggedIn()) this.refresh(); }

  refresh() {
    this.api.unassignedDeliveries().subscribe({
      next: r => this.unassigned.set(r.deliveries ?? []), error: () => {},
    });
    this.api.myDeliveries(false).subscribe({
      next: r => {
        const all = r.deliveries ?? [];
        this.mine.set(all);
        this.activeMine.set(all.filter(d => d.status === 'ASSIGNED' || d.status === 'PICKED_UP'));
        this.doneMine.set(all.filter(d => d.status === 'DELIVERED' || d.status === 'CANCELLED'));
      },
      error: () => {},
    });
  }

  claim(id: number) {
    this.api.claimDelivery(id).subscribe({ next: () => this.refresh(), error: e => alert(e.error?.error?.message ?? 'Claim failed') });
  }

  advance(d: any) {
    this.api.transitionDelivery(d.id, NEXT[d.status]).subscribe({ next: () => this.refresh(), error: e => alert(e.error?.error?.message ?? 'Failed') });
  }
}
