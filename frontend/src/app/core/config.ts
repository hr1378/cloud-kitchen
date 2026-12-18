// Production serves the API on the same origin through nginx. During `ng
// serve`, use the Flask dev server through the Angular proxy configuration.
const runtimeApiOrigin = (globalThis as typeof globalThis & { __API_ORIGIN__?: string }).__API_ORIGIN__;
const location = globalThis.location;
export const API_ORIGIN = runtimeApiOrigin ||
  (location?.port === '4200' ? 'http://localhost:4200' : location?.origin ?? 'http://localhost:8080');
export const API = `${API_ORIGIN}/api/v1`;
