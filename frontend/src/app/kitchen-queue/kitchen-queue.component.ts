import { Component, inject, signal, OnInit, OnDestroy } from '@angular/core';
import { CommonModule } from '@angular/common';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { Subscription } from 'rxjs';
import { ApiService } from '../core/api.service';
import { AuthService } from '../core/auth.service';
import { SseService } from '../core/sse.service';
import { Kitchen, MenuItem, NEXT_STATUS, Order } from '../core/models';
import { API_ORIGIN } from '../core/config';

interface QueueMessage {
  type: string;
  orders?: { id: number; order_number: string; status: string; version: number;
             created_at: string | null; total: string; items_count: number }[];
}

const STATUS_ORDER = ['PENDING', 'CONFIRMED', 'PREPARING', 'READY', 'OUT_FOR_DELIVERY'];

@Component({
  selector: 'app-kitchen-queue',
  imports: [CommonModule, RouterLink],
  template: `
    <div class="head">
      <h1>Kitchen queue</h1>
      <span class="muted">Kitchen #{{ kitchenId }} · live updates</span>
      <a routerLink="/">← Customer view</a>
    </div>

    <button class="refresh" (click)="load()" [disabled]="loading()">{{ loading() ? 'Refreshing…' : 'Refresh queue' }}</button>
    <div class="board">
      @for (col of columns; track col.status) {
        <div class="column">
          <h3>{{ label(col.status) }} <span class="count">{{ col.orders.length }}</span></h3>
          @for (o of col.orders; track o.id) {
            <div class="card">
              <div class="card-head">
                <strong>#{{ o.order_number }}</strong>
                <span class="muted">{{ o.total }}</span>
              </div>
              <div class="muted">{{ itemCount(o) }} item(s) · v{{ o.version }}</div>
              <div class="actions">
                @if (o.status === 'PENDING') {
                  <button class="primary" (click)="advance(o, 'CONFIRMED')" [disabled]="busyOrder() === o.id">Accept</button>
                }
                @if (next(o.status); as ns) {
                  <button class="primary" (click)="advance(o, ns)" [disabled]="busyOrder() === o.id">{{ busyOrder() === o.id ? 'Saving…' : label(ns) }}</button>
                }
                <button class="danger" (click)="cancel(o)" [disabled]="busyOrder() === o.id">Cancel</button>
                <a class="link" [routerLink]="['/orders', o.id]">Details</a>
              </div>
            </div>
          } @empty {
            <p class="muted empty">—</p>
          }
        </div>
      }
    </div>

    @if (canManagePhotos()) {
      <section class="photos">
        <h2>Dish photos
          <button class="link-btn" (click)="togglePhotos()">{{ showPhotos() ? 'Hide' : 'Manage' }}</button>
        </h2>
        @if (showPhotos()) {
          @if (menuLoading()) { <p class="muted">Loading menu…</p> }
          @if (menuError()) { <p class="error">{{ menuError() }}</p> }
          @for (cat of menu()?.categories ?? []; track cat.id) {
            <h3 class="cat">{{ cat.name }}</h3>
            <div class="photo-grid">
              @for (item of cat.items; track item.id) {
                <div class="photo-card">
                  <img [src]="imgUrl(item.image_url)" [alt]="item.name" loading="lazy" />
                  <div class="photo-name">{{ item.name }}</div>
                  <div class="photo-actions">
                    <label class="upload-btn" [class.busy]="photoBusy() === item.id">
                      {{ photoBusy() === item.id ? 'Uploading…' : 'Upload' }}
                      <input type="file" accept="image/png,image/jpeg,image/webp,image/gif"
                             hidden (change)="onFile(item, $event)" />
                    </label>
                    @if (isCustom(item)) {
                      <button (click)="resetPhoto(item)" [disabled]="photoBusy() === item.id">Reset</button>
                    }
                  </div>
                  @if (photoMsg()[item.id]; as m) { <div class="muted small">{{ m }}</div> }
                </div>
              }
            </div>
          }
        }
      </section>
    }

    @if (error()) {
      <p class="error">{{ error() }}</p>
      @if (error()?.includes('role')) {
        <p class="muted">Kitchen staff must <a routerLink="/login">sign in</a> with a kitchen-operator or admin account (e.g. kitchen&#64;cloudkitchen.dev).</p>
      }
    }
  `,
  styles: [`
    .head { display: flex; align-items: baseline; gap: 1rem; }
    .refresh { margin: .4rem 0; border: 1px solid #ded9cf; background: #fff; border-radius: 8px; padding: .5rem .75rem; cursor: pointer; }
    .muted { color: #868e96; font-size: .85rem; }
    .board { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 1rem; margin-top: 1rem; }
    .column { background: #f8f9fa; border-radius: 12px; padding: .75rem; min-height: 200px; }
    .column h3 { margin: 0 0 .75rem; font-size: .95rem; }
    .count { background: #dee2e6; border-radius: 999px; padding: .05rem .5rem; font-size: .8rem; }
    .card { background: #fff; border: 1px solid #e9ecef; border-radius: 8px; padding: .7rem; margin-bottom: .6rem; }
    .card-head { display: flex; justify-content: space-between; }
    .actions { display: flex; flex-wrap: wrap; gap: .4rem; margin-top: .5rem; }
    button { border: 1px solid #dee2e6; background: #fff; border-radius: 6px; padding: .3rem .6rem; font-size: .8rem; cursor: pointer; }
    button.primary { background: #2f9e44; color: #fff; border-color: #2f9e44; }
    button.danger { color: #c92a2a; border-color: #ffc9c9; }
    .link { font-size: .8rem; align-self: center; }
    .empty { text-align: center; }
    .error { color: #c92a2a; }
    .photos { margin-top: 2rem; }
    .photos h2 { display: flex; align-items: center; gap: .75rem; }
    .link-btn { font-size: .8rem; font-weight: 400; }
    .cat { font-size: .9rem; color: #868e96; margin: 1rem 0 .5rem; }
    .photo-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); gap: .75rem; }
    .photo-card { border: 1px solid #e9ecef; border-radius: 10px; padding: .6rem; background: #fff; }
    .photo-card img { width: 100%; height: 90px; object-fit: cover; border-radius: 8px; background: #f1f3f5; }
    .photo-name { font-size: .8rem; font-weight: 600; margin: .4rem 0; }
    .photo-actions { display: flex; gap: .4rem; }
    .upload-btn { border: 1px solid #dee2e6; background: #fff; border-radius: 6px; padding: .3rem .6rem; font-size: .78rem; cursor: pointer; }
    .upload-btn.busy { opacity: .5; }
    .small { font-size: .75rem; }
  `],
})
export class KitchenQueueComponent implements OnInit, OnDestroy {
  private route = inject(ActivatedRoute);
  private api = inject(ApiService);
  private auth = inject(AuthService);
  private sse = inject(SseService);

  kitchenId = 0;
  orders = signal<Order[]>([]);
  error = signal<string | null>(null);
  loading = signal(false);
  busyOrder = signal<number | null>(null);
  columns = STATUS_ORDER.map(status => ({ status, orders: [] as Order[] }));
  private subs: Subscription[] = [];
  private pollTimer?: ReturnType<typeof setInterval>;
  private lastQueueSignature = '';

  menu = signal<Kitchen | null>(null);
  showPhotos = signal(false);
  menuLoading = signal(false);
  menuError = signal<string | null>(null);
  photoBusy = signal<number | null>(null);
  photoMsg = signal<Record<number, string>>({});

  ngOnInit() {
    this.kitchenId = Number(this.route.snapshot.paramMap.get('kitchenId'));
    this.load();

    this.subs.push(
      this.sse.stream<QueueMessage>(this.api.kitchenStreamUrl(this.kitchenId)).subscribe({
        next: m => {
          if (m.type === 'queue' && m.orders) {
            const signature = m.orders.map(o => `${o.id}:${o.status}:${o.version}`).join('|');
            if (signature !== this.lastQueueSignature) {
              this.lastQueueSignature = signature;
              this.load();
            }
          }
        },
        error: () => {},
      }),
    );
    this.pollTimer = setInterval(() => this.load(), 30000);
  }

  ngOnDestroy() { this.subs.forEach(s => s.unsubscribe()); if (this.pollTimer) clearInterval(this.pollTimer); }

  load() {
    if (this.loading()) return;
    this.loading.set(true);
    this.error.set(null);
    this.api.kitchenQueue(this.kitchenId).subscribe({
      next: r => {
        this.orders.set(r.orders);
        this.lastQueueSignature = r.orders.map(o => `${o.id}:${o.status}:${o.version}`).join('|');
        this.columns = STATUS_ORDER.map(status => ({
          status,
          orders: r.orders.filter(o => o.status === status),
        }));
        this.loading.set(false);
      },
      error: e => { this.error.set(e.error?.error?.message || 'Failed to load queue'); this.loading.set(false); },
    });
  }

  label(s: string) { return s.charAt(0) + s.slice(1).toLowerCase().replace(/_/g, ' '); }
  itemCount(o: Order) { return o.items.reduce((n, i) => n + i.quantity, 0); }
  next(status: string) { return NEXT_STATUS[status]; }

  advance(o: Order, to: string) {
    if (this.busyOrder()) return;
    this.busyOrder.set(o.id);
    this.api.transitionOrder(o.id, to, o.version).subscribe({
      next: () => { this.busyOrder.set(null); this.load(); },
      error: e => { this.busyOrder.set(null); this.error.set(e.error?.error?.message || 'Transition failed'); },
    });
  }

  cancel(o: Order) {
    if (!confirm(`Cancel order ${o.order_number}?`)) return;
    this.busyOrder.set(o.id);
    this.api.cancelOrder(o.id, o.version, 'kitchen cancelled').subscribe({
      next: () => { this.busyOrder.set(null); this.load(); },
      error: e => { this.busyOrder.set(null); this.error.set(e.error?.error?.message || 'Cancel failed'); },
    });
  }

  // ---- dish photos (owner-managed; falls back to SVG art) ----

  canManagePhotos(): boolean {
    const u = this.auth.user();
    return !!u && (u.role === 'kitchen_operator' || u.role === 'admin');
  }

  isCustom(item: MenuItem): boolean {
    return !!item.image_url?.startsWith('/static/uploads/');
  }

  imgUrl(path?: string | null): string {
    if (!path) return '';
    return path.startsWith('http') ? path : `${API_ORIGIN}${path}`;
  }

  togglePhotos() {
    const show = !this.showPhotos();
    this.showPhotos.set(show);
    if (show && !this.menu() && !this.menuLoading()) this.loadMenu();
  }

  private loadMenu() {
    this.menuLoading.set(true);
    this.menuError.set(null);
    this.api.getKitchen(this.kitchenId).subscribe({
      next: k => { this.menu.set(k); this.menuLoading.set(false); },
      error: e => {
        this.menuError.set(e.error?.error?.message || 'Could not load menu');
        this.menuLoading.set(false);
      },
    });
  }

  private patchItemImage(itemId: number, imageUrl: string | null) {
    const m = this.menu();
    if (!m) return;
    this.menu.set({
      ...m,
      categories: (m.categories ?? []).map(c => ({
        ...c,
        items: c.items.map(i => i.id === itemId ? { ...i, image_url: imageUrl } : i),
      })),
    });
  }

  private setPhotoMsg(itemId: number, msg: string) {
    this.photoMsg.set({ ...this.photoMsg(), [itemId]: msg });
  }

  onFile(item: MenuItem, ev: Event) {
    const input = ev.target as HTMLInputElement;
    const file = input.files?.[0];
    input.value = '';
    if (!file) return;
    this.photoBusy.set(item.id);
    this.setPhotoMsg(item.id, '');
    this.api.uploadItemImage(this.kitchenId, item.id, file).subscribe({
      next: updated => {
        this.patchItemImage(item.id, updated.image_url);
        this.setPhotoMsg(item.id, 'Photo updated');
        this.photoBusy.set(null);
      },
      error: e => {
        this.setPhotoMsg(item.id, e.error?.error?.message || 'Upload failed');
        this.photoBusy.set(null);
      },
    });
  }

  resetPhoto(item: MenuItem) {
    if (!confirm(`Reset "${item.name}" to the default illustration?`)) return;
    this.photoBusy.set(item.id);
    this.api.resetItemImage(this.kitchenId, item.id).subscribe({
      next: updated => {
        this.patchItemImage(item.id, updated.image_url);
        this.setPhotoMsg(item.id, 'Reset to default art');
        this.photoBusy.set(null);
      },
      error: e => {
        this.setPhotoMsg(item.id, e.error?.error?.message || 'Reset failed');
        this.photoBusy.set(null);
      },
    });
  }
}
