import { Component, inject, signal, OnInit, OnDestroy } from '@angular/core';
import { CommonModule } from '@angular/common';
import { RouterLink } from '@angular/router';
import { ApiService } from '../core/api.service';
import { AuthService } from '../core/auth.service';

interface LogLine { ts: string; container: string; line: string; }

@Component({
  selector: 'app-ops',
  imports: [CommonModule, RouterLink],
  template: `
    <h1>Ops <span class="muted small">dev screen — auto-refresh 15s</span></h1>
    @if (!auth.isLoggedIn()) {
      <p><a routerLink="/login">Sign in</a> with an admin account.</p>
    } @else if (auth.user()?.role !== 'admin') {
      <p class="error">Admin role required.</p>
    } @else {
      <div class="kpis">
        <div class="kpi" [class.bad]="!readyzOk()">
          <span class="num">{{ readyzOk() ? 'OK' : 'FAIL' }}</span>
          <span class="lbl">API readiness</span>
        </div>
        <div class="kpi" [class.bad]="db() && db()!.active_connections > 20">
          <span class="num">{{ db()?.active_connections ?? '—' }}</span>
          <span class="lbl">DB connections</span>
        </div>
        <div class="kpi">
          <span class="num">{{ targetsUp() }}/{{ targetsTotal() }}</span>
          <span class="lbl">Scrape targets up</span>
        </div>
        <div class="kpi">
          <span class="num">{{ fmt(rate()) }}/s</span>
          <span class="lbl">Request rate (5m)</span>
        </div>
        <div class="kpi" [class.bad]="errRate() > 0.01">
          <span class="num">{{ fmt(errRate() * 100) }}%</span>
          <span class="lbl">Error rate (5m)</span>
        </div>
        <div class="kpi">
          <span class="num">{{ fmt(p99()) }}ms</span>
          <span class="lbl">p99 latency</span>
        </div>
      </div>

      <div class="grid">
        <section>
          <h2>Health</h2>
          <table>
            <tr><th>Check</th><th>Status</th></tr>
            @for (c of readyzChecks(); track c.name) {
              <tr><td>{{ c.name }}</td>
                <td [class.ok]="c.ok" [class.bad]="!c.ok">{{ c.ok ? 'ok' : 'fail' }}</td></tr>
            }
            @if (db(); as d) {
              <tr><td>postgres (Supabase)</td><td class="ok">connected</td></tr>
              <tr><td>db version</td><td class="muted">{{ d.version }}</td></tr>
              <tr><td>db client</td><td class="muted">{{ d.client_addr || '—' }}</td></tr>
            }
          </table>
        </section>

        <section>
          <h2>Scrape targets</h2>
          <table>
            <tr><th>Job</th><th>Target</th><th>Health</th></tr>
            @for (t of targets(); track t.job + t.instance) {
              <tr>
                <td>{{ t.job }}</td><td class="muted">{{ t.instance }}</td>
                <td [class.ok]="t.health === 'up'" [class.bad]="t.health !== 'up'">{{ t.health }}</td>
              </tr>
            }
          </table>
        </section>
      </div>

      <div class="grid">
        <section>
          <h2>Top routes by request rate</h2>
          <table>
            <tr><th>Route</th><th>req/s</th><th>errors/s</th></tr>
            @for (r of topRoutes(); track r.route) {
              <tr><td class="mono">{{ r.route }}</td><td>{{ fmt(r.rate) }}</td><td>{{ fmt(r.err) }}</td></tr>
            }
            @if (!topRoutes().length) { <tr><td colspan="3" class="muted">No traffic yet</td></tr> }
          </table>
        </section>

        <section>
          <h2>Redis</h2>
          <table>
            <tr><th>Metric</th><th>Value</th></tr>
            <tr><td>ops/s</td><td>{{ fmt(redisOps()) }}</td></tr>
            <tr><td>memory</td><td>{{ redisMem() }}</td></tr>
            <tr><td>connected clients</td><td>{{ redisClients() }}</td></tr>
          </table>
        </section>
      </div>

      <section>
        <h2>Recent container logs <span class="muted small">(Loki, last 30 min)</span></h2>
        <div class="logs">
          @for (l of logs(); track $index) {
            <div class="log-line">
              <span class="log-ts">{{ l.ts }}</span>
              <span class="log-c">{{ l.container }}</span>
              <span class="log-m">{{ l.line }}</span>
            </div>
          }
          @if (!logs().length) { <p class="muted">No logs — is Promtail running?</p> }
        </div>
      </section>
    }
  `,
  styles: [`
    .kpis { display: flex; flex-wrap: wrap; gap: .75rem; margin: 1rem 0; }
    .kpi { border: 1px solid #e9ecef; border-radius: 10px; padding: .8rem 1rem;
      min-width: 120px; background: #fff; }
    .kpi.bad { border-color: #c92a2a; }
    .kpi.bad .num { color: #c92a2a; }
    .kpi .num { display: block; font-size: 1.3rem; font-weight: 700; color: #2b8a3e; }
    .kpi .lbl { font-size: .78rem; color: #868e96; }
    .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(320px, 1fr));
      gap: 1.5rem; }
    table { border-collapse: collapse; width: 100%; }
    th, td { border: 1px solid #eee; padding: .4rem .7rem; text-align: left; font-size: .85rem; }
    h2 { font-size: 1rem; }
    .muted { color: #868e96; }
    .small { font-size: .8rem; font-weight: 400; }
    .mono { font-family: ui-monospace, monospace; font-size: .78rem; }
    .ok { color: #2b8a3e; font-weight: 600; }
    .bad { color: #c92a2a; font-weight: 600; }
    .error { color: #c92a2a; }
    .logs { max-height: 340px; overflow-y: auto; border: 1px solid #eee;
      border-radius: 8px; padding: .5rem; background: #fafafa; }
    .log-line { display: flex; gap: .6rem; font-family: ui-monospace, monospace;
      font-size: .75rem; padding: .15rem 0; }
    .log-ts { color: #868e96; white-space: nowrap; }
    .log-c { color: #6741d9; white-space: nowrap; min-width: 110px; }
    .log-m { word-break: break-all; }
    section { margin-bottom: 1.5rem; }
  `],
})
export class OpsComponent implements OnInit, OnDestroy {
  api = inject(ApiService);
  auth = inject(AuthService);

  readyz = signal<any>(null);
  db = signal<any>(null);
  targets = signal<any[]>([]);
  rate = signal(0);
  errRate = signal(0);
  p99 = signal(0);
  topRoutes = signal<{ route: string; rate: number; err: number }[]>([]);
  redisOps = signal(0);
  redisMem = signal('—');
  redisClients = signal<number | string>('—');
  logs = signal<LogLine[]>([]);

  private timer: any = null;

  ngOnInit() {
    if (this.auth.user()?.role !== 'admin') return;
    this.refresh();
    this.timer = setInterval(() => this.refresh(), 15000);
  }

  ngOnDestroy() { clearInterval(this.timer); }

  refresh() {
    this.api.opsReadyz().subscribe({ next: r => this.readyz.set(r), error: () => this.readyz.set(null) });
    this.api.adminDbStatus().subscribe({ next: r => this.db.set(r), error: () => this.db.set(null) });
    this.api.prometheusTargets().subscribe(r => {
      const ts = (r.data?.activeTargets || []).map((t: any) => ({
        job: t.labels?.job || '?', instance: t.scrapeUrl || t.labels?.instance || '',
        health: t.health,
      }));
      this.targets.set(ts);
    });
    this.api.prometheusQuery('sum(rate(http_requests_total[5m]))').subscribe(r => {
      this.rate.set(this.firstValue(r));
    });
    this.api.prometheusQuery('sum(rate(http_errors_total[5m])) / sum(rate(http_requests_total[5m]))').subscribe(r => {
      this.errRate.set(this.firstValue(r));
    });
    this.api.prometheusQuery('max(http_request_duration_ms{quantile="0.99"})').subscribe(r => {
      this.p99.set(this.firstValue(r));
    });
    this.api.prometheusQuery('topk(8, sum by (route) (rate(http_requests_total[5m])))').subscribe(r => {
      const rows = (r.data?.result || []).map((x: any) => ({
        route: x.metric?.route || '?',
        rate: parseFloat(x.value?.[1] || '0'),
        err: 0,
      }));
      this.topRoutes.set(rows);
    });
    this.api.prometheusQuery('sum(rate(redis_commands_processed_total[5m]))').subscribe(r => {
      this.redisOps.set(this.firstValue(r));
    });
    this.api.prometheusQuery('redis_memory_used_bytes').subscribe(r => {
      const b = this.firstValue(r);
      this.redisMem.set(b ? (b / 1048576).toFixed(1) + ' MB' : '—');
    });
    this.api.prometheusQuery('redis_connected_clients').subscribe(r => {
      this.redisClients.set(this.firstValue(r) || '—');
    });
    this.api.lokiRecentLogs(40).subscribe(r => {
      const lines: LogLine[] = [];
      for (const stream of r.data?.result || []) {
        const container = stream.stream?.container || '?';
        for (const [ns, text] of stream.values || []) {
          const ts = new Date(Number(BigInt(ns) / 1000000n)).toLocaleTimeString();
          lines.push({ ts, container, line: String(text).slice(0, 300) });
        }
      }
      lines.sort((a, b) => b.ts.localeCompare(a.ts));
      this.logs.set(lines.slice(0, 40));
    });
  }

  private firstValue(r: any): number {
    const v = r?.data?.result?.[0]?.value?.[1];
    return v == null ? 0 : parseFloat(v);
  }

  readyzOk(): boolean {
    const checks = this.readyz()?.checks;
    return !!checks && Object.values(checks).every(v => v === 'ok');
  }
  readyzChecks(): { name: string; ok: boolean }[] {
    const checks = this.readyz()?.checks || {};
    return Object.entries(checks).map(([name, v]) => ({ name, ok: v === 'ok' }));
  }
  targetsUp(): number { return this.targets().filter(t => t.health === 'up').length; }
  targetsTotal(): number { return this.targets().length; }

  fmt(n: number): string {
    if (n >= 100) return n.toFixed(0);
    if (n >= 1) return n.toFixed(2);
    return n.toFixed(4);
  }
}
