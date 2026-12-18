import { Component, inject, signal, OnInit } from '@angular/core';
import { CommonModule } from '@angular/common';
import { RouterLink } from '@angular/router';
import { ApiService } from '../core/api.service';
import { AuthService } from '../core/auth.service';

const ROLES = ['customer', 'kitchen_operator', 'chef', 'delivery_partner', 'admin'];

@Component({
  selector: 'app-admin',
  imports: [CommonModule, RouterLink],
  template: `
    <h1>Admin</h1>
    @if (!auth.isLoggedIn()) {
      <p><a routerLink="/login">Sign in</a> with an admin account.</p>
    } @else if (auth.user()?.role !== 'admin') {
      <p class="error">Admin role required.</p>
    } @else {
      <h2>Users & roles</h2>
      <table>
        <tr><th>Email</th><th>Role</th><th></th></tr>
        @for (u of users(); track u.id) {
          <tr>
            <td>{{ u.email }}</td>
            <td>{{ u.role }}</td>
            <td>
              <select [value]="u.role" (change)="setRole(u, $any($event.target).value)">
                @for (r of roles; track r) { <option [value]="r">{{ r }}</option> }
              </select>
            </td>
          </tr>
        }
      </table>

      <h2>Customers &amp; order history</h2>
      @for (c of customers(); track c.id) {
        <div class="cust">
          <h3>{{ c.email }} <span class="muted">({{ c.orders.length }} orders)</span></h3>
          @for (o of c.orders; track o.id) {
            <div class="order-row">
              <div>
                <strong>#{{ o.order_number }}</strong>
                <span class="muted"> · {{ o.kitchen }} · {{ o.created_at | date:'MMM d, HH:mm' }}</span>
                <div class="muted">
                  {{ itemSummary(o) }}
                </div>
              </div>
              <div class="order-meta">
                <span class="status" [class]="'status ' + o.status.toLowerCase()">{{ o.status }}</span>
                <span>{{ money(o.total) }}</span>
                @if (cancellable(o)) {
                  <button class="cancel" (click)="cancelOrder(c, o)">Cancel</button>
                }
              </div>
            </div>
          } @empty {
            <p class="muted">No orders yet.</p>
          }
        </div>
      }
      @if (!customers().length) { <p class="muted">No registered customers.</p> }

      <h2>Delivery partners</h2>
      <table>
        <tr><th>Name</th><th>Vehicle</th><th>Active</th></tr>
        @for (p of partners(); track p.id) {
          <tr><td>{{ p.name }}</td><td>{{ p.vehicle }}</td><td>{{ p.is_active ? 'yes' : 'no' }}</td></tr>
        }
      </table>

      <h2>Messaging</h2>
      @if (lag(); as l) {
        <p>Unpublished outbox: <strong>{{ l.unpublished_outbox }}</strong></p>
        @for (c of l.consumers; track c.name) {
          <p>{{ c.name }}: lag {{ c.lag }} (cursor {{ c.last_outbox_id }})</p>
        }
      }
      <h3>Dead letters</h3>
      @for (d of deadLetters(); track d.id) {
        <div class="card">
          <strong>#{{ d.id }} {{ d.event_type }}</strong> · {{ d.consumer }} · {{ d.failed_at }}
          <div class="muted">{{ d.error }}</div>
          <button (click)="replay(d.id)">Replay</button>
        </div>
      }
      @if (!deadLetters().length) { <p class="muted">No pending dead letters.</p> }
    }
  `,
  styles: [`
    table { border-collapse: collapse; margin-bottom: 1.5rem; }
    th, td { border: 1px solid #ddd; padding: .4rem .8rem; text-align: left; font-size: .9rem; }
    .card { border: 1px solid #ddd; border-radius: 8px; padding: .75rem; margin-bottom: .5rem; max-width: 640px; }
    .muted { color: #868e96; font-size: .8rem; }
    .error { color: #c92a2a; }
    .cust { border: 1px solid #eee; border-radius: 10px; padding: .75rem 1rem; margin-bottom: .75rem; max-width: 780px; }
    .cust h3 { margin: .2rem 0 .5rem; font-size: .95rem; }
    .order-row { display: flex; justify-content: space-between; gap: 1rem; padding: .45rem 0; border-top: 1px solid #f1f3f5; }
    .order-meta { display: flex; align-items: center; gap: .6rem; white-space: nowrap; }
    .status { font-size: .72rem; font-weight: 600; padding: .1rem .5rem; border-radius: 999px; background: #e9ecef; }
    .status.delivered { background: #d3f9d8; }
    .status.cancelled, .status.failed { background: #ffe3e3; }
    .status.pending, .status.confirmed, .status.preparing { background: #fff3bf; }
    .status.ready, .status.out_for_delivery { background: #d0ebff; }
    button { padding: .3rem .7rem; border: none; border-radius: 6px; background: #e8590c; color: #fff; cursor: pointer; }
    button.cancel { background: #fff; color: #c92a2a; border: 1px solid #ffc9c9; }
  `],
})
export class AdminComponent implements OnInit {
  api = inject(ApiService);
  auth = inject(AuthService);
  users = signal<any[]>([]);
  customers = signal<any[]>([]);
  partners = signal<any[]>([]);
  deadLetters = signal<any[]>([]);
  lag = signal<any>(null);
  readonly roles = ROLES;

  ngOnInit() {
    if (this.auth.user()?.role !== 'admin') return;
    this.api.adminUsers().subscribe(r => this.users.set(r.users));
    this.api.adminCustomers().subscribe(r => this.customers.set(r.customers));
    this.api.adminPartners().subscribe(r => this.partners.set(r.partners));
    this.api.deadLetters(true).subscribe(r => this.deadLetters.set(r.dead_letters));
    this.api.consumerLag().subscribe(r => this.lag.set(r));
  }

  setRole(u: any, role: string) {
    this.api.setUserRole(u.id, role).subscribe({ next: () => u.role = role });
  }

  replay(id: number) {
    this.api.replayDeadLetter(id).subscribe({
      next: () => this.deadLetters.set(this.deadLetters().filter(d => d.id !== id)),
    });
  }

  money(v: any): string {
    return '$' + Number(v || 0).toFixed(2);
  }

  itemSummary(o: any): string {
    return (o.items || []).map((i: any) => `${i.quantity}× ${i.name}`).join(', ');
  }

  cancellable(o: any): boolean {
    return !['DELIVERED', 'CANCELLED', 'FAILED'].includes(o.status);
  }

  cancelOrder(c: any, o: any) {
    if (!confirm(`Cancel order ${o.order_number} for ${c.email}?`)) return;
    this.api.cancelOrder(o.id, o.version, 'cancelled by owner').subscribe({
      next: () => this.api.adminCustomers().subscribe(r => this.customers.set(r.customers)),
      error: e => alert(e.error?.error?.message || 'Cancel failed'),
    });
  }
}
