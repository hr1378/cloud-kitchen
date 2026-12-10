import { Injectable } from '@angular/core';
import { HttpClient, HttpHeaders, HttpParams } from '@angular/common/http';
import { Observable } from 'rxjs';
import { AuthService } from './auth.service';
import { Kitchen, Order, Quote } from './models';

const API = 'http://localhost:8000/api/v1';

@Injectable({ providedIn: 'root' })
export class ApiService {
  constructor(private http: HttpClient, private auth: AuthService) {}

  private headers(): HttpHeaders {
    let h = new HttpHeaders();
    if (this.auth.token) {
      h = h.set('Authorization', `Bearer ${this.auth.token}`);
    }
    return h.set('X-Customer-Ref', this.customerRef());
  }

  customerRef(): string {
    let ref = localStorage.getItem('ck-customer-ref');
    if (!ref) {
      ref = crypto.randomUUID();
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

  quote(kitchenId: number, items: unknown[]): Observable<Quote> {
    return this.http.post<Quote>(`${API}/orders/quote`, { kitchen_id: kitchenId, items });
  }

  checkout(body: {
    kitchen_id: number;
    items: unknown[];
    delivery_address: Record<string, string>;
    delivery_notes?: string;
  }): Observable<Order> {
    return this.http.post<Order>(`${API}/orders`, body, { headers: this.headers() });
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
    return this.http.get<{ orders: Order[] }>(`${API}/orders/kitchen/${kitchenId}/queue`);
  }

  orderStreamUrl(orderId: number): string {
    return `http://localhost:8000/api/v1/stream/orders/${orderId}`;
  }

  kitchenStreamUrl(kitchenId: number): string {
    return `http://localhost:8000/api/v1/stream/kitchens/${kitchenId}`;
  }
}
