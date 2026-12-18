import { Injectable, signal } from '@angular/core';
import { HttpClient, HttpHeaders } from '@angular/common/http';
import { Observable, Subject, tap } from 'rxjs';
import { API } from './config';

const TOKEN_KEY = 'ck-auth-token';
const USER_KEY = 'ck-auth-user';

export interface AuthUser {
  id: number;
  email: string;
  role?: string;
  kitchen_id?: number | null;
}

interface AuthResponse {
  token: string;
  user: AuthUser;
}

@Injectable({ providedIn: 'root' })
export class AuthService {
  private readonly _user = signal<AuthUser | null>(this.loadUser());
  readonly user = this._user.asReadonly();
  private readonly _authChanges = new Subject<AuthUser | null>();
  readonly authChanges = this._authChanges.asObservable();
  readonly isLoggedIn = () => this._user() !== null;

  constructor(private http: HttpClient) {}

  get token(): string | null {
    return localStorage.getItem(TOKEN_KEY);
  }

  private loadUser(): AuthUser | null {
    try {
      const u = localStorage.getItem(USER_KEY);
      return u ? JSON.parse(u) : null;
    } catch {
      return null;
    }
  }

  private save(res: AuthResponse) {
    localStorage.setItem(TOKEN_KEY, res.token);
    localStorage.setItem(USER_KEY, JSON.stringify(res.user));
    this._user.set(res.user);
    this._authChanges.next(res.user);
  }

  login(email: string, password: string): Observable<AuthResponse> {
    return this.http.post<AuthResponse>(`${API}/auth/login`, { email, password })
      .pipe(tap(r => this.save(r)));
  }

  register(email: string, password: string): Observable<AuthResponse> {
    return this.http.post<AuthResponse>(`${API}/auth/register`, { email, password })
      .pipe(tap(r => this.save(r)));
  }

  logout() {
    const token = this.token;
    // fire-and-forget revoke; local state clears regardless
    const headers = token ? new HttpHeaders({ Authorization: `Bearer ${token}` }) : undefined;
    this.http.post(`${API}/auth/logout`, {}, { headers }).subscribe({ error: () => {} });
    localStorage.removeItem(TOKEN_KEY);
    localStorage.removeItem(USER_KEY);
    this._user.set(null);
    this._authChanges.next(null);
  }
}
