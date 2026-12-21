"""Standalone Locust load test for the Cloud Kitchen Platform API.

Usage (from repository root):
    python3 -m venv loadtest/.venv
    loadtest/.venv/bin/pip install -r loadtest/requirements.txt

    # Web UI mode (http://localhost:8089):
    loadtest/.venv/bin/locust -f loadtest/locustfile.py --host http://127.0.0.1:8000

    # Headless read + quote + staff ops baseline (safe, non-destructive):
    loadtest/.venv/bin/locust -f loadtest/locustfile.py --host http://127.0.0.1:8000 \
        --headless -u 25 -r 5 -t 30s

    # Include authenticated cart + checkout writes (mutates DB orders/stock):
    loadtest/.venv/bin/locust -f loadtest/locustfile.py --host http://127.0.0.1:8000 \
        --headless -u 15 -r 3 -t 30s --enable-checkout

Notes on auth & rate limiting:
    /api/v1/auth/login and /api/v1/auth/register are rate-limited to 10 requests
    per 5 minutes per client IP. To avoid tripping the rate limiter during load
    tests from a single runner IP, this script authenticates each seeded account
    at most once on test start (or uses LOCUST_*_TOKEN environment variables) and
    reuses the bearer tokens across virtual users.
"""

from __future__ import annotations

import json
import logging
import math
import os
import random
import tempfile
import threading
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import gevent
import requests
from gevent.lock import Semaphore
from locust import HttpUser, between, events, tag, task
from requests.adapters import HTTPAdapter

log = logging.getLogger("cloudkitchen.loadtest")

DEFAULT_CUSTOMER_ACCOUNTS = [
    ("ana@cloudkitchen.dev", "ana12345"),
    ("bob@cloudkitchen.dev", "bob12345"),
    ("cy@cloudkitchen.dev", "cy12345"),
    ("dana@cloudkitchen.dev", "dana12345"),
    ("customer@cloudkitchen.dev", "customer12345"),
]

SEARCH_QUERIES = ["burger", "bowl", "taco", "ramen", "pasta", "salad", "bbq", "chicken"]
DIET_FILTERS = ["vegetarian", "vegan", "gluten-free", "spicy"]
CHAT_PROMPTS = [
    "hi",
    "recommend something spicy",
    "what vegetarian options do you have?",
    "show me popular dishes",
]


@dataclass
class TokenSession:
    email: str
    token: str
    user: dict[str, Any]
    cart_lock: Semaphore = field(default_factory=lambda: Semaphore(1))


@dataclass
class CatalogItem:
    kitchen_id: int
    kitchen_slug: str
    min_order_amount: float
    item_id: int
    name: str
    price: float
    required_options: list[dict[str, int]]


class SharedTestState:
    """Thread/greenlet-safe catalog and pre-authenticated session pool."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.initialized = False
        self.kitchens: list[dict[str, Any]] = []
        self.catalog_items: list[CatalogItem] = []
        self.customer_sessions: list[TokenSession] = []
        self.staff_session: TokenSession | None = None
        self.admin_session: TokenSession | None = None
        self.enable_checkout = False

    def reset(self) -> None:
        with self._lock:
            self.initialized = False
            self.kitchens = []
            self.catalog_items = []
            self.customer_sessions = []
            self.staff_session = None
            self.admin_session = None


STATE = SharedTestState()


@events.init_command_line_parser.add_listener
def _add_cli_options(parser) -> None:
    parser.add_argument(
        "--enable-checkout",
        action="store_true",
        default=os.getenv("LOCUST_ENABLE_CHECKOUT", "").lower() in {"1", "true", "yes"},
        help="Also exercise PUT /orders/cart and POST /orders checkout (mutates DB orders/stock).",
    )
    parser.add_argument(
        "--skip-auth",
        action="store_true",
        default=os.getenv("LOCUST_SKIP_AUTH", "").lower() in {"1", "true", "yes"},
        help="Skip startup login and run anonymous browse/search/quote/health tasks only.",
    )
    parser.add_argument(
        "--staff-email",
        default=os.getenv("LOCUST_STAFF_EMAIL", "kitchen@cloudkitchen.dev"),
        help="Seeded kitchen operator email for KitchenStaffUser tasks.",
    )
    parser.add_argument(
        "--staff-password",
        default=os.getenv("LOCUST_STAFF_PASSWORD", "kitchen12345"),
        help="Seeded kitchen operator password.",
    )
    parser.add_argument(
        "--admin-email",
        default=os.getenv("LOCUST_ADMIN_EMAIL", "admin@cloudkitchen.dev"),
        help="Seeded admin email for OpsHealthUser admin lag check.",
    )
    parser.add_argument(
        "--admin-password",
        default=os.getenv("LOCUST_ADMIN_PASSWORD", "admin12345"),
        help="Seeded admin password.",
    )


TOKEN_CACHE_PATH = Path(tempfile.gettempdir()) / "cloudkitchen_locust_tokens.json"


def _load_token_cache() -> dict[str, dict[str, str]]:
    try:
        if TOKEN_CACHE_PATH.exists():
            data = json.loads(TOKEN_CACHE_PATH.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
    except Exception:
        pass
    return {}


def _save_token_cache(cache: dict[str, dict[str, str]]) -> None:
    try:
        TOKEN_CACHE_PATH.write_text(json.dumps(cache), encoding="utf-8")
    except Exception:
        pass


def _resolve_token(http: requests.Session, base_url: str, token: str, label: str) -> TokenSession | None:
    try:
        resp = http.get(
            f"{base_url}/api/v1/auth/me",
            headers={"Authorization": f"Bearer {token}"},
            timeout=10,
        )
        if resp.status_code == 200:
            user = resp.json().get("user") or {}
            return TokenSession(email=user.get("email", label), token=token, user=user)
    except requests.RequestException as exc:
        log.warning("Failed verifying %s token: %s", label, exc)
    return None


def _get_or_login(
    http: requests.Session,
    base_url: str,
    email: str,
    password: str,
    token_cache: dict[str, dict[str, str]],
) -> TokenSession | None:
    cached = (token_cache.get(base_url) or {}).get(email)
    if cached:
        sess = _resolve_token(http, base_url, cached, email)
        if sess is not None:
            return sess

    try:
        resp = http.post(
            f"{base_url}/api/v1/auth/login",
            json={"email": email, "password": password},
            timeout=10,
        )
        if resp.status_code == 200:
            data = resp.json()
            token = data["token"]
            token_cache.setdefault(base_url, {})[email] = token
            return TokenSession(email=email, token=token, user=data.get("user") or {})
        log.warning("Startup login skipped for %s (HTTP %s: %s)", email, resp.status_code, resp.text[:160])
    except requests.RequestException as exc:
        log.warning("Startup login failed for %s: %s", email, exc)
    return None


def _fetch_kitchen_items(http: requests.Session, base_url: str, kitchen: dict[str, Any]) -> list[CatalogItem]:
    kid = kitchen["id"]
    items: list[CatalogItem] = []
    try:
        detail_resp = http.get(f"{base_url}/api/v1/kitchens/{kid}", timeout=10)
        if detail_resp.status_code != 200:
            return items
        detail = detail_resp.json()
    except requests.RequestException:
        return items

    min_order = float(detail.get("min_order_amount") or 0)
    for cat in detail.get("categories") or []:
        for item in cat.get("items") or []:
            if not item.get("is_available", True):
                continue
            req_opts: list[dict[str, int]] = []
            valid_options = True
            for grp in item.get("option_groups") or []:
                min_sel = int(grp.get("min_select") or 0)
                opts = grp.get("options") or []
                if min_sel > len(opts):
                    valid_options = False
                    break
                for opt in opts[:min_sel]:
                    req_opts.append({"group_id": grp["id"], "option_id": opt["id"]})
            if not valid_options:
                continue
            items.append(
                CatalogItem(
                    kitchen_id=kid,
                    kitchen_slug=detail.get("slug", ""),
                    min_order_amount=min_order,
                    item_id=item["id"],
                    name=item["name"],
                    price=float(item.get("price") or 10.0),
                    required_options=req_opts,
                )
            )
    return items


def _discover_catalog(http: requests.Session, base_url: str) -> tuple[list[dict[str, Any]], list[CatalogItem]]:
    kitchens: list[dict[str, Any]] = []
    items: list[CatalogItem] = []

    try:
        resp = http.get(f"{base_url}/api/v1/kitchens", params={"limit": 50}, timeout=10)
        resp.raise_for_status()
        kitchens = resp.json().get("kitchens") or []
    except requests.RequestException as exc:
        log.error("Failed to fetch /api/v1/kitchens at test start: %s", exc)
        return kitchens, items

    jobs = [gevent.spawn(_fetch_kitchen_items, http, base_url, k) for k in kitchens]
    gevent.joinall(jobs, timeout=15)
    for job in jobs:
        if job.value:
            items.extend(job.value)
    return kitchens, items


@events.test_start.add_listener
def _on_test_start(environment, **_kwargs) -> None:
    STATE.reset()
    base_url = (environment.host or "http://127.0.0.1:8000").rstrip("/")
    opts = environment.parsed_options
    STATE.enable_checkout = bool(getattr(opts, "enable_checkout", False))

    http = requests.Session()
    adapter = HTTPAdapter(pool_connections=32, pool_maxsize=32)
    http.mount("http://", adapter)
    http.mount("https://", adapter)
    try:
        catalog_job = gevent.spawn(_discover_catalog, http, base_url)
        token_cache = _load_token_cache()

        auth_jobs = {}
        if not getattr(opts, "skip_auth", False):
            env_cust = os.getenv("LOCUST_CUSTOMER_TOKEN")
            if env_cust:
                auth_jobs["cust_env"] = gevent.spawn(_resolve_token, http, base_url, env_cust, "LOCUST_CUSTOMER_TOKEN")
            else:
                accounts = DEFAULT_CUSTOMER_ACCOUNTS if STATE.enable_checkout else DEFAULT_CUSTOMER_ACCOUNTS[:2]
                for idx, (email, pw) in enumerate(accounts):
                    auth_jobs[f"cust_{idx}"] = gevent.spawn(_get_or_login, http, base_url, email, pw, token_cache)

            env_staff = os.getenv("LOCUST_STAFF_TOKEN")
            if env_staff:
                auth_jobs["staff"] = gevent.spawn(_resolve_token, http, base_url, env_staff, "LOCUST_STAFF_TOKEN")
            else:
                auth_jobs["staff"] = gevent.spawn(
                    _get_or_login, http, base_url, opts.staff_email, opts.staff_password, token_cache
                )

            env_admin = os.getenv("LOCUST_ADMIN_TOKEN")
            if env_admin:
                auth_jobs["admin"] = gevent.spawn(_resolve_token, http, base_url, env_admin, "LOCUST_ADMIN_TOKEN")
            else:
                auth_jobs["admin"] = gevent.spawn(
                    _get_or_login, http, base_url, opts.admin_email, opts.admin_password, token_cache
                )

        gevent.joinall([catalog_job, *auth_jobs.values()], timeout=20)
        kitchens, catalog_items = catalog_job.value or ([], [])
        STATE.kitchens = kitchens
        STATE.catalog_items = catalog_items

        for key, job in auth_jobs.items():
            sess = job.value
            if sess is None:
                continue
            if key.startswith("cust_"):
                STATE.customer_sessions.append(sess)
            elif key == "staff":
                STATE.staff_session = sess
            elif key == "admin":
                STATE.admin_session = sess

        _save_token_cache(token_cache)
    finally:
        http.close()

    log.info(
        "Discovered %d open kitchens and %d orderable menu items | auth pool: %d customer(s), staff=%s, admin=%s (checkout=%s)",
        len(STATE.kitchens),
        len(STATE.catalog_items),
        len(STATE.customer_sessions),
        bool(STATE.staff_session),
        bool(STATE.admin_session),
        STATE.enable_checkout,
    )
    STATE.initialized = True


def _build_line(item: CatalogItem) -> dict[str, Any]:
    unit_price = max(item.price, 0.01)
    qty = max(1, min(50, math.ceil(item.min_order_amount / unit_price))) if item.min_order_amount > 0 else 1
    return {
        "menu_item_id": item.item_id,
        "quantity": qty,
        "options": item.required_options,
        "name": item.name,
        "unit_price": f"{unit_price:.2f}",
    }


class CustomerUser(HttpUser):
    """Simulates customers browsing kitchens, searching, quoting, and ordering."""

    weight = 10
    wait_time = between(0.5, 2.5)

    def on_start(self) -> None:
        self.session: TokenSession | None = (
            random.choice(STATE.customer_sessions) if STATE.customer_sessions else None
        )

    def _auth_headers(self) -> dict[str, str]:
        if not self.session:
            return {}
        return {"Authorization": f"Bearer {self.session.token}"}

    @tag("read", "browse")
    @task(5)
    def browse_kitchens(self) -> None:
        params: dict[str, Any] = {"limit": 50}
        if random.random() < 0.25:
            params["q"] = random.choice(["Kitchen", "Tokyo", "Nonna", "Verde"])
        self.client.get("/api/v1/kitchens", params=params, name="GET /api/v1/kitchens")

    @tag("read", "browse")
    @task(4)
    def view_kitchen_and_menu(self) -> None:
        if not STATE.kitchens:
            return
        k = random.choice(STATE.kitchens)
        kid = k["id"]
        self.client.get(f"/api/v1/kitchens/{kid}", name="GET /api/v1/kitchens/:id")
        if random.random() < 0.5:
            self.client.get(f"/api/v1/menus/kitchens/{kid}", name="GET /api/v1/menus/kitchens/:id")

    @tag("read", "search")
    @task(3)
    def search_catalog(self) -> None:
        params: dict[str, Any] = {"q": random.choice(SEARCH_QUERIES), "limit": 20}
        if random.random() < 0.3:
            params["diet"] = random.choice(DIET_FILTERS)
        if random.random() < 0.3:
            params["max_price"] = 20
        self.client.get("/api/v1/search", params=params, name="GET /api/v1/search")

    @tag("read", "search")
    @task(2)
    def search_nearby_kitchens(self) -> None:
        self.client.get(
            "/api/v1/search/kitchens/near",
            params={"lat": 40.01, "lng": -105.27, "radius_km": 15},
            name="GET /api/v1/search/kitchens/near",
        )

    @tag("read")
    @task(2)
    def check_kitchen_capacity(self) -> None:
        if not STATE.kitchens:
            return
        kid = random.choice(STATE.kitchens)["id"]
        self.client.get(f"/api/v1/kitchens/{kid}/capacity", name="GET /api/v1/kitchens/:id/capacity")

    @tag("quote")
    @task(2)
    def quote_order(self) -> None:
        if not STATE.catalog_items:
            return
        item = random.choice(STATE.catalog_items)
        payload = {
            "kitchen_id": item.kitchen_id,
            "items": [_build_line(item)],
        }
        self.client.post("/api/v1/orders/quote", json=payload, name="POST /api/v1/orders/quote")

    @tag("chat")
    @task(1)
    def chat_assistant(self) -> None:
        if random.random() < 0.4:
            self.client.get("/api/v1/chat/greeting", name="GET /api/v1/chat/greeting")
        else:
            self.client.post(
                "/api/v1/chat/message",
                json={"message": random.choice(CHAT_PROMPTS)},
                name="POST /api/v1/chat/message",
            )

    @tag("auth", "read")
    @task(2)
    def authenticated_customer_reads(self) -> None:
        if not self.session:
            return
        headers = self._auth_headers()
        self.client.get("/api/v1/auth/me", headers=headers, name="GET /api/v1/auth/me")
        self.client.get("/api/v1/orders/cart", headers=headers, name="GET /api/v1/orders/cart")
        self.client.get(
            "/api/v1/orders",
            params={"limit": 20, "offset": 0},
            headers=headers,
            name="GET /api/v1/orders",
        )

    @tag("checkout", "write")
    @task(1)
    def save_cart_and_checkout(self) -> None:
        if not STATE.enable_checkout or not self.session or not STATE.catalog_items:
            return
        item = random.choice(STATE.catalog_items)
        line = _build_line(item)
        headers = self._auth_headers()

        # Serialize cart write -> checkout per shared user token so greenlets
        # sharing one demo account don't overwrite each other's Redis cart.
        with self.session.cart_lock:
            with self.client.put(
                "/api/v1/orders/cart",
                json={"kitchen_id": item.kitchen_id, "items": [line]},
                headers=headers,
                name="PUT /api/v1/orders/cart",
                catch_response=True,
            ) as cart_resp:
                if cart_resp.status_code != 200:
                    cart_resp.failure(f"Cart update failed ({cart_resp.status_code})")
                    return
                cart_resp.success()

            checkout_headers = {**headers, "Idempotency-Key": f"locust-{uuid.uuid4()}"}
            with self.client.post(
                "/api/v1/orders",
                json={
                    "delivery_address": {
                        "line1": "100 Load Test Ave",
                        "city": "Springfield",
                        "zip": "80302",
                    },
                    "delivery_notes": "Locust load test",
                },
                headers=checkout_headers,
                name="POST /api/v1/orders",
                catch_response=True,
            ) as order_resp:
                if order_resp.status_code == 201:
                    order_resp.success()
                elif order_resp.status_code == 409:
                    # Stock exhaustion or kitchen capacity limit under sustained write load
                    # is an expected guard rather than a 5xx server failure.
                    code = ""
                    try:
                        code = (order_resp.json().get("error") or {}).get("code", "")
                    except ValueError:
                        pass
                    if code in {"OUT_OF_STOCK", "KITCHEN_AT_CAPACITY", "KITCHEN_CLOSED"}:
                        order_resp.success()
                    else:
                        order_resp.failure(f"Unexpected 409 on checkout: {order_resp.text[:160]}")
                else:
                    order_resp.failure(f"Checkout failed ({order_resp.status_code}): {order_resp.text[:160]}")


class KitchenStaffUser(HttpUser):
    """Simulates kitchen operators polling the prep queue and dashboard."""

    weight = 2
    wait_time = between(2.0, 5.0)

    def on_start(self) -> None:
        self.session = STATE.staff_session
        self.kitchen_id = (
            (self.session.user.get("kitchen_id") if self.session else None)
            or (STATE.kitchens[0]["id"] if STATE.kitchens else 1)
        )

    @tag("staff", "read")
    @task(3)
    def poll_kitchen_queue(self) -> None:
        if not self.session:
            return
        self.client.get(
            f"/api/v1/orders/kitchen/{self.kitchen_id}/queue",
            headers={"Authorization": f"Bearer {self.session.token}"},
            name="GET /api/v1/orders/kitchen/:id/queue",
        )

    @tag("staff", "read")
    @task(1)
    def view_kitchen_dashboard(self) -> None:
        if not self.session:
            return
        self.client.get(
            f"/api/v1/kitchens/{self.kitchen_id}/dashboard",
            headers={"Authorization": f"Bearer {self.session.token}"},
            name="GET /api/v1/kitchens/:id/dashboard",
        )


class OpsHealthUser(HttpUser):
    """Simulates health probes, Prometheus scrapes, and admin lag monitoring."""

    weight = 1
    wait_time = between(3.0, 7.0)

    @tag("ops")
    @task(3)
    def health_and_readiness(self) -> None:
        self.client.get("/healthz", name="GET /healthz")
        self.client.get("/readyz", name="GET /readyz")

    @tag("ops")
    @task(1)
    def prometheus_metrics(self) -> None:
        self.client.get("/metrics", name="GET /metrics")

    @tag("ops", "admin")
    @task(1)
    def admin_event_lag(self) -> None:
        if not STATE.admin_session:
            return
        self.client.get(
            "/api/v1/admin/events/lag",
            headers={"Authorization": f"Bearer {STATE.admin_session.token}"},
            name="GET /api/v1/admin/events/lag",
        )
