"""Cross-cutting middleware: request IDs, RED metrics, security headers,
login rate limiting, structured access logging."""

import json
import logging
import time
import uuid
from collections import defaultdict

from flask import Flask, g, jsonify, request

from .extensions import get_redis

log = logging.getLogger("http")

# In-process RED metrics (per-worker; aggregate via logs/Prometheus later).
# Buckets keep memory bounded.
_metrics = {
    "requests": defaultdict(int),   # "METHOD /path-template" -> count
    "errors": defaultdict(int),
    "durations": defaultdict(list), # route -> last N durations (ms)
}
MAX_SAMPLES = 512

LOGIN_RATE_LIMIT = 10        # attempts
LOGIN_RATE_WINDOW = 300      # seconds


def register_middleware(app: Flask):
    @app.before_request
    def _request_id():
        g.request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:16]
        g.start = time.perf_counter()

    @app.after_request
    def _after(resp):
        elapsed_ms = (time.perf_counter() - g.get("start", time.perf_counter())) * 1000
        route = request.url_rule.rule if request.url_rule else request.path
        key = f"{request.method} {route}"
        _metrics["requests"][key] += 1
        if resp.status_code >= 500:
            _metrics["errors"][key] += 1
        durs = _metrics["durations"][key]
        durs.append(elapsed_ms)
        if len(durs) > MAX_SAMPLES:
            del durs[: len(durs) - MAX_SAMPLES]

        resp.headers["X-Request-ID"] = g.request_id
        # security headers
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        if request.is_secure or app.config.get("FORCE_HTTPS"):
            resp.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"

        log.info(json.dumps({
            "request_id": g.request_id, "method": request.method,
            "path": request.path, "status": resp.status_code,
            "ms": round(elapsed_ms, 1), "ip": request.remote_addr,
        }))
        return resp

    @app.errorhandler(Exception)
    def _unhandled(e):
        from werkzeug.exceptions import HTTPException
        if isinstance(e, HTTPException):
            # Routing/HTTP errors (404, 405, ...) keep their real status
            return jsonify({"error": {"code": e.name or "HTTP_ERROR",
                                      "message": e.description}}), e.code
        log.exception("unhandled error request_id=%s", getattr(g, "request_id", "?"))
        return jsonify({"error": {"code": "INTERNAL", "message": "Internal server error"}}), 500

    @app.get("/metrics")
    def metrics():
        """Prometheus-ish text exposition (minimal RED metrics)."""
        lines = []
        for key, count in _metrics["requests"].items():
            method, _, route = key.partition(" ")
            lines.append(f'http_requests_total{{method="{method}",route="{route}"}} {count}')
        for key, count in _metrics["errors"].items():
            method, _, route = key.partition(" ")
            lines.append(f'http_errors_total{{method="{method}",route="{route}"}} {count}')
        for key, durs in _metrics["durations"].items():
            if not durs:
                continue
            s = sorted(durs)
            method, _, route = key.partition(" ")
            lines.append(f'http_request_duration_ms{{method="{method}",route="{route}",quantile="0.5"}} {s[len(s)//2]:.1f}')
            lines.append(f'http_request_duration_ms{{method="{method}",route="{route}",quantile="0.99"}} {s[int(len(s)*0.99)]:.1f}')
        return "\n".join(lines) + "\n", 200, {"Content-Type": "text/plain; version=0.0.4"}

    @app.get("/healthz")
    def liveness():
        return {"status": "ok"}

    @app.get("/readyz")
    def readiness():
        """Readiness: DB + Redis reachable."""
        checks = {}
        try:
            from .extensions import db
            db.session.execute(db.text("SELECT 1"))
            checks["db"] = "ok"
        except Exception:
            checks["db"] = "fail"
        try:
            get_redis().ping()
            checks["redis"] = "ok"
        except Exception:
            checks["redis"] = "fail"
        ok = all(v == "ok" for v in checks.values())
        return {"checks": checks}, 200 if ok else 503


def rate_limit_auth(fn, action="login"):
    """Fixed-window rate limit on auth endpoints via Redis (10 req / 5 min / IP)."""
    import functools

    @functools.wraps(fn)
    def wrapper(*a, **kw):
        try:
            r = get_redis()
            ip = request.remote_addr or "unknown"
            k = f"rl:{action}:{ip}"
            count = r.incr(k)
            if count == 1:
                r.expire(k, LOGIN_RATE_WINDOW)
            if count > LOGIN_RATE_LIMIT:
                return jsonify({"error": {"code": "RATE_LIMITED", "message": "Too many attempts; try again later"}}), 429
        except Exception:
            log.exception("authentication rate limiter unavailable")
            return jsonify({"error": {"code": "AUTH_UNAVAILABLE", "message": "Authentication is temporarily unavailable"}}), 503
        return fn(*a, **kw)
    return wrapper
