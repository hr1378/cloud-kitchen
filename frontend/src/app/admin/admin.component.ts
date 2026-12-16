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
    button { padding: .3rem .7rem; border: none; border-radius: 6px; background: #e8590c; color: #fff; cursor: pointer; }
  `],
})
export class AdminComponent implements OnInit {
  api = inject(ApiService);
  auth = inject(AuthService);
  users = signal<any[]>([]);
  partners = signal<any[]>([]);
  deadLetters = signal<any[]>([]);
  lag = signal<any>(null);
  readonly roles = ROLES;

  ngOnInit() {
    if (this.auth.user()?.role !== 'admin') return;
    this.api.adminUsers().subscribe(r => this.users.set(r.users));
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
}
