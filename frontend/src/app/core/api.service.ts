import { Injectable } from '@angular/core';
import { HttpClient, HttpHeaders, HttpParams } from '@angular/common/http';
import { Observable } from 'rxjs';
import { AuthService } from './auth.service';
import { API, API_ORIGIN } from './config';
import { CheckoutResult, Kitchen, MenuItem, Order, Quote } from './models';


@Injectable({ providedIn: 'root' })
export class ApiService {
  constructor(private http: HttpClient, private auth: AuthService) {}

  private headers(token = this.auth.token): HttpHeaders {
    let h = new HttpHeaders();
    if (token) {
      h = h.set('Authorization', `Bearer ${token}`);
    }
    return h.set('X-Customer-Ref', this.customerRef());
  }

  customerRef(): string {
    let ref = localStorage.getItem('ck-customer-ref');
    if (!ref) {
      ref = globalThis.crypto?.randomUUID?.() ?? `${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}-${Math.random().toString(36).slice(2)}`;
      localStorage.setItem('ck-customer-ref', ref);
    }
    return ref;
  }

  listKitchens(): Observable<{ kitchens: Kitchen[] }> {
    return this.http.get<{ kitchens: Kitchen[] }>(`${API}/kitchens`);
  }

  getKitchen(id: number): Observable<Kitchen> {
    return this.http.get<Kitchen>(`${API}/kitchens/${id}`);
  }

  quote(kitchenId: number, items: unknown[], promoCode?: string): Observable<Quote> {
    return this.http.post<Quote>(`${API}/orders/quote`, {
      kitchen_id: kitchenId, items, promo_code: promoCode || undefined,
    });
  }

  checkout(body: {
    kitchen_id: number;
    items?: unknown[];
    delivery_address: Record<string, string>;
    delivery_notes?: string;
  }, idempotencyKey?: string): Observable<Order | CheckoutResult> {
    let headers = this.headers();
    if (idempotencyKey) headers = headers.set('Idempotency-Key', idempotencyKey);
    return this.http.post<Order | CheckoutResult>(`${API}/orders`, body, { headers });
  }

  getCart(token = this.auth.token): Observable<{ kitchen_id: number | null; items: any[] }> {
    return this.http.get<{ kitchen_id: number | null; items: any[] }>(`${API}/orders/cart`, { headers: this.headers(token) });
  }

  saveCart(cart: { kitchen_id: number | null; items: unknown[] }, token = this.auth.token): Observable<{ kitchen_id: number | null; items: any[] }> {
    let headers = this.headers(token);
    headers = token ? headers.set('Authorization', `Bearer ${token}`) : headers.delete('Authorization');
    return this.http.put<{ kitchen_id: number | null; items: any[] }>(`${API}/orders/cart`, cart, { headers });
  }

  getOrder(id: number): Observable<Order> {
    return this.http.get<Order>(`${API}/orders/${id}`, { headers: this.headers() });
  }

  listOrders(): Observable<{ orders: Order[] }> {
    const params = new HttpParams().set('customer_ref', this.customerRef());
    return this.http.get<{ orders: Order[] }>(`${API}/orders`,
      { params, headers: this.headers() });
  }

  cancelOrder(id: number, version: number, reason?: string): Observable<Order> {
    return this.http.post<Order>(`${API}/orders/${id}/cancel`,
      { version, reason }, { headers: this.headers() });
  }

  transitionOrder(id: number, toStatus: string, version?: number, note?: string): Observable<Order> {
    return this.http.post<Order>(`${API}/orders/${id}/transition`,
      { to_status: toStatus, version, note, actor: 'kitchen-ui' },
      { headers: this.headers() });
  }

  kitchenQueue(kitchenId: number): Observable<{ orders: Order[] }> {
    return this.http.get<{ orders: Order[] }>(`${API}/orders/kitchen/${kitchenId}/queue`,
      { headers: this.headers() });
  }

  uploadItemImage(kitchenId: number, itemId: number, file: File): Observable<MenuItem> {
    const fd = new FormData();
    fd.append('file', file);
    return this.http.post<MenuItem>(
      `${API}/menus/kitchens/${kitchenId}/items/${itemId}/image`, fd,
      { headers: this.headers() });
  }

  resetItemImage(kitchenId: number, itemId: number): Observable<MenuItem> {
    return this.http.delete<MenuItem>(
      `${API}/menus/kitchens/${kitchenId}/items/${itemId}/image`,
      { headers: this.headers() });
  }

  assignUserKitchen(userId: number, kitchenId: number | null): Observable<any> {
    return this.http.post(`${API}/admin/users/${userId}/kitchen`,
      { kitchen_id: kitchenId }, { headers: this.headers() });
  }

  search(q: string, opts: { diet?: string; cuisine?: string; min_price?: number; max_price?: number } = {}):
      Observable<{ items: any[]; kitchens: Kitchen[] }> {
    let params = new HttpParams().set('q', q).set('limit', 30);
    if (opts.diet) params = params.set('diet', opts.diet);
    if (opts.cuisine) params = params.set('cuisine', opts.cuisine);
    if (opts.min_price != null) params = params.set('min_price', opts.min_price);
    if (opts.max_price != null) params = params.set('max_price', opts.max_price);
    return this.http.get<{ items: any[]; kitchens: Kitchen[] }>(`${API}/search`, { params });
  }

  kitchensNear(lat: number, lng: number, radiusKm = 10):
      Observable<{ kitchens: (Kitchen & { distance_km: number })[] }> {
    const params = new HttpParams().set('lat', lat).set('lng', lng).set('radius_km', radiusKm);
    return this.http.get<{ kitchens: (Kitchen & { distance_km: number })[] }>(
      `${API}/search/kitchens/near`, { params });
  }

  // ---- delivery partner ----
  myDeliveries(active = true): Observable<{ deliveries: any[] }> {
    const params = new HttpParams().set('active', active);
    return this.http.get<{ deliveries: any[] }>(`${API}/delivery/partners/me/deliveries`,
      { params, headers: this.headers() });
  }
  claimDelivery(id: number): Observable<any> {
    return this.http.post(`${API}/delivery/deliveries/${id}/claim`, {}, { headers: this.headers() });
  }
  transitionDelivery(id: number, toStatus: string): Observable<any> {
    return this.http.post(`${API}/delivery/deliveries/${id}/transition`,
      { to_status: toStatus }, { headers: this.headers() });
  }
  unassignedDeliveries(): Observable<{ deliveries: any[] }> {
    return this.http.get<{ deliveries: any[] }>(`${API}/delivery/unassigned`,
      { headers: this.headers() });
  }
  assignDelivery(id: number, partnerId: number): Observable<any> {
    return this.http.post(`${API}/delivery/deliveries/${id}/assign`,
      { partner_id: partnerId }, { headers: this.headers() });
  }

  // ---- admin ----
  adminCustomers(): Observable<{ customers: any[] }> {
    return this.http.get<{ customers: any[] }>(`${API}/admin/customers`, { headers: this.headers() });
  }
  adminUsers(): Observable<{ users: any[] }> {
    return this.http.get<{ users: any[] }>(`${API}/admin/users`, { headers: this.headers() });
  }
  setUserRole(userId: number, role: string): Observable<any> {
    return this.http.post(`${API}/admin/users/${userId}/role`, { role }, { headers: this.headers() });
  }
  adminPartners(): Observable<{ partners: any[] }> {
    return this.http.get<{ partners: any[] }>(`${API}/admin/partners`, { headers: this.headers() });
  }
  createPartner(body: { name: string; phone?: string; vehicle?: string; user_id?: number }): Observable<any> {
    return this.http.post(`${API}/admin/partners`, body, { headers: this.headers() });
  }
  deadLetters(pending = true): Observable<{ dead_letters: any[] }> {
    return this.http.get<{ dead_letters: any[] }>(`${API}/admin/events/dead-letters`,
      { params: new HttpParams().set('pending', pending), headers: this.headers() });
  }
  replayDeadLetter(id: number): Observable<any> {
    return this.http.post(`${API}/admin/events/dead-letters/${id}/replay`, {}, { headers: this.headers() });
  }
  consumerLag(): Observable<any> {
    return this.http.get(`${API}/admin/events/lag`, { headers: this.headers() });
  }
  kitchenStats(kitchenId: number): Observable<any> {
    return this.http.get(`${API}/admin/kitchens/${kitchenId}/stats`, { headers: this.headers() });
  }
  analytics(): Observable<any> {
    return this.http.get(`${API}/admin/analytics`, { headers: this.headers() });
  }

  // ---- chatbot ----
  chat(message: string): Observable<any> {
    return this.http.post(`${API}/chat/message`, { message });
  }

  // ---- ops / observability (via nginx proxy) ----
  opsReadyz(): Observable<any> {
    return this.http.get(`${API_ORIGIN}/readyz`);
  }
  prometheusTargets(): Observable<any> {
    return this.http.get(`${API_ORIGIN}/prometheus/api/v1/targets`);
  }
  prometheusQuery(query: string): Observable<any> {
    return this.http.get(`${API_ORIGIN}/prometheus/api/v1/query`,
      { params: new HttpParams().set('query', query) });
  }
  lokiRecentLogs(limit = 40): Observable<any> {
    const end = Date.now() * 1e6;
    const start = end - 30 * 60 * 1e9; // last 30 min, in nanoseconds
    return this.http.get(`${API_ORIGIN}/loki/loki/api/v1/query_range`, {
      params: new HttpParams()
        .set('query', '{container=~".+"}')
        .set('limit', limit)
        .set('start', start)
        .set('end', end),
    });
  }
  adminDbStatus(): Observable<any> {
    return this.http.get(`${API}/admin/db-status`, { headers: this.headers() });
  }

  orderStreamUrl(orderId: number): string {
    const path = `/api/v1/stream/orders/${orderId}`;
    if (this.auth.token) {
      return `${API_ORIGIN}${path}?token=${encodeURIComponent(this.auth.token)}`;
    }
    return `${API_ORIGIN}${path}?customer_ref=${encodeURIComponent(this.customerRef())}`;
  }

  kitchenStreamUrl(kitchenId: number): string {
    const t = this.auth.token ? `?token=${encodeURIComponent(this.auth.token)}` : '';
    return `${API_ORIGIN}/api/v1/stream/kitchens/${kitchenId}${t}`;
  }
}
