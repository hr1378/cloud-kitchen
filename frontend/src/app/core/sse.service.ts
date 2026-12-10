import { Injectable, NgZone } from '@angular/core';
import { Observable } from 'rxjs';

@Injectable({ providedIn: 'root' })
export class SseService {
  constructor(private zone: NgZone) {}

  /** Subscribe to an SSE endpoint; messages are delivered inside Angular's zone. */
  stream<T = unknown>(url: string): Observable<T> {
    return new Observable<T>(subscriber => {
      const es = new EventSource(url);

      es.onmessage = (ev) => {
        try {
          this.zone.run(() => subscriber.next(JSON.parse(ev.data) as T));
        } catch {
          // non-JSON keepalive
        }
      };
      es.onerror = () => {
        if (es.readyState === EventSource.CLOSED) {
          subscriber.error(new Error('SSE closed'));
        }
        // otherwise EventSource auto-reconnects
      };

      return () => es.close();
    });
  }
}
