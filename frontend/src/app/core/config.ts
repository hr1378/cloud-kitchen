// Single entry point for backend URLs — the nginx reverse proxy / LB.
// Direct backend (bypassing the proxy): http://localhost:8000
export const API_ORIGIN = 'http://localhost:8080';
export const API = `${API_ORIGIN}/api/v1`;
