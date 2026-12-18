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
    @if (!auth.isLoggedIn() || auth.user()?.role !== 'delivery_partner') {
      <p>Sign in as a delivery partner to see your deliveries. <a routerLink="/login">Sign in</a></p>
    } @else {
      @if (error()) { <div class="error" role="alert">{{ error() }}</div> }
      @if (loading()) { <p class="muted" role="status">Updating deliveries…</p> }
      <div class="section-head"><h2>Available nearby</h2><button (click)="refresh()" [disabled]="loading()">Refresh</button></div>
      @if (unassigned().length === 0) { <p class="muted">No unassigned deliveries.</p> }
      @for (d of unassigned(); track d.id) {
        <div class="card">
          <div><strong>Order #{{ d.order_number }}</strong> · {{ d.items?.length ?? 0 }} items</div>
          <div class="muted">{{ d.pickup?.address }} → {{ d.dropoff?.address }}</div>
          <button (click)="claim(d.id)" [disabled]="busyId() === d.id">{{ busyId() === d.id ? 'Claiming…' : 'Claim delivery' }}</button>
        </div>
      }

      <h2>My deliveries</h2>
      @if (activeMine().length === 0) { <p class="muted">Nothing assigned yet.</p> }
      @for (d of activeMine(); track d.id) {
        <div class="card">
          <div><strong>Order #{{ d.order_number }}</strong> — {{ d.status }}</div>
          <div class="muted">{{ d.pickup?.address }} → {{ d.dropoff?.address }}</div>
          @if (d.status !== 'DELIVERED' && d.status !== 'CANCELLED') {
            <button (click)="advance(d)" [disabled]="busyId() === d.id">{{ busyId() === d.id ? 'Updating…' : label(NEXT[d.status] ?? 'Update') }}</button>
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
    .section-head { display: flex; justify-content: space-between; align-items: center; }
    .muted { color: #868e96; font-size: .85rem; }
    .card.done { opacity: .65; }
    button { margin-top: .5rem; padding: .4rem .9rem; border: none; border-radius: 6px; background: #e8590c; color: #fff; cursor: pointer; }
    button:disabled { opacity: .55; cursor: wait; }
    .error { padding: .7rem; margin: .7rem 0; border-radius: 8px; color: #9a2d22; background: #fff0eb; }
  `],
})
export class PartnerComponent implements OnInit {
  api = inject(ApiService);
  auth = inject(AuthService);
  unassigned = signal<any[]>([]);
  mine = signal<any[]>([]);
  activeMine = signal<any[]>([]);
  doneMine = signal<any[]>([]);
  loading = signal(false);
  busyId = signal<number | null>(null);
  error = signal<string | null>(null);
  readonly NEXT = NEXT;

  ngOnInit() { if (this.auth.isLoggedIn()) this.refresh(); }

  refresh() {
    if (this.loading()) return;
    this.loading.set(true);
    this.error.set(null);
    let pending = 2;
    const complete = () => { pending -= 1; if (!pending) this.loading.set(false); };
    this.api.unassignedDeliveries().subscribe({
      next: r => { this.unassigned.set(r.deliveries ?? []); complete(); },
      error: e => { this.error.set(e.error?.error?.message || 'Could not load available deliveries'); complete(); },
    });
    this.api.myDeliveries(false).subscribe({
        next: r => {
        const all = r.deliveries ?? [];
        this.mine.set(all);
        this.activeMine.set(all.filter(d => d.status === 'ASSIGNED' || d.status === 'PICKED_UP'));
        this.doneMine.set(all.filter(d => d.status === 'DELIVERED' || d.status === 'CANCELLED'));
          complete();
      },
      error: e => { this.error.set(e.error?.error?.message || 'Could not load your deliveries'); complete(); },
    });
  }

  claim(id: number) {
    if (this.busyId()) return;
    this.busyId.set(id);
    this.api.claimDelivery(id).subscribe({ next: () => { this.busyId.set(null); this.refresh(); }, error: e => { this.error.set(e.error?.error?.message ?? 'Claim failed'); this.busyId.set(null); } });
  }

  advance(d: any) {
    if (this.busyId()) return;
    this.busyId.set(d.id);
    this.api.transitionDelivery(d.id, NEXT[d.status]).subscribe({ next: () => { this.busyId.set(null); this.refresh(); }, error: e => { this.error.set(e.error?.error?.message ?? 'Could not update delivery'); this.busyId.set(null); } });
  }

  label(value: string) { return value.replace(/_/g, ' ').toLowerCase().replace(/\b\w/g, c => c.toUpperCase()); }
}
