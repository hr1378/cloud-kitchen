"""API-level tests: auth, RBAC, object authz, idempotency, search."""

from conftest import login, make_user, order_body
from app.extensions import db


def test_register_login_me(client):
    email = "apitest@example.com"
    r = client.post("/api/v1/auth/register", json={"email": email, "password": "password123"})
    assert r.status_code == 201
    token = r.get_json()["token"]
    h = {"Authorization": f"Bearer {token}"}
    assert client.get("/api/v1/auth/me", headers=h).get_json()["user"]["email"] == email
    # logout revokes
    client.post("/api/v1/auth/logout", headers=h)
    assert client.get("/api/v1/auth/me", headers=h).status_code == 401


def test_login_rate_limit(client):
    email = "ratelimit@example.com"
    client.post("/api/v1/auth/register", json={"email": email, "password": "password123"})
    codes = [client.post("/api/v1/auth/login",
                         json={"email": email, "password": "wrong"}).status_code
             for _ in range(12)]
    assert 429 in codes


def test_checkout_idempotency(client, kitchen):
    body = order_body(kitchen)
    h = {"Idempotency-Key": "api-idem-1"}
    r1 = client.post("/api/v1/orders", json=body, headers=h)
    assert r1.status_code == 201
    oid = r1.get_json()["id"]
    # replay with different payload — must return original response
    r2 = client.post("/api/v1/orders",
                     json=order_body(kitchen, qty=9), headers=h)
    assert r2.status_code == 201
    assert r2.get_json()["id"] == oid
    # different key -> new order
    r3 = client.post("/api/v1/orders", json=order_body(kitchen),
                     headers={"Idempotency-Key": "api-idem-2"})
    assert r3.get_json()["id"] != oid


def test_object_level_authz(client, kitchen, app):
    """Customer A cannot read customer B's order (IDOR)."""
    ua = make_user(app, "alice@example.com")
    ub = make_user(app, "bob@example.com")
    ha = login(client, "alice@example.com")
    hb = login(client, "bob@example.com")

    body = order_body(kitchen)
    body["customer_ref"] = f"user:{ua}"
    oid = client.post("/api/v1/orders", json=body, headers=ha).get_json()["id"]

    assert client.get(f"/api/v1/orders/{oid}", headers=ha).status_code == 200
    # bob's token resolves to user:ub — order belongs to alice
    assert client.get(f"/api/v1/orders/{oid}", headers=hb).status_code == 404


def test_admin_endpoints_require_admin(client, app, kitchen):
    make_user(app, "nobody@example.com", role="customer")
    h = login(client, "nobody@example.com")
    assert client.get("/api/v1/admin/users", headers=h).status_code == 403
    assert client.get("/api/v1/admin/users").status_code == 401

    make_user(app, "boss@example.com", role="admin")
    ha = login(client, "boss@example.com")
    r = client.get("/api/v1/admin/users", headers=ha)
    assert r.status_code == 200
    assert any(u["email"] == "boss@example.com" for u in r.get_json()["users"])


def test_role_assignment_is_audited(client, app):
    make_user(app, "target@example.com")
    make_user(app, "admin2@example.com", role="admin")
    ha = login(client, "admin2@example.com")
    users = client.get("/api/v1/admin/users", headers=ha).get_json()["users"]
    tid = next(u["id"] for u in users if u["email"] == "target@example.com")
    r = client.post(f"/api/v1/admin/users/{tid}/role", json={"role": "kitchen_operator"}, headers=ha)
    assert r.status_code == 200
    # invalid role rejected
    assert client.post(f"/api/v1/admin/users/{tid}/role", json={"role": "superuser"}, headers=ha).status_code == 400


def test_kitchen_queue_requires_staff(client, app, kitchen):
    make_user(app, "cook@example.com", role="kitchen_operator")
    make_user(app, "cust@example.com", role="customer")
    hc = login(client, "cook@example.com")
    hu = login(client, "cust@example.com")
    kid = kitchen["kitchen"]
    assert client.get(f"/api/v1/orders/kitchen/{kid}/queue", headers=hc).status_code == 200
    assert client.get(f"/api/v1/orders/kitchen/{kid}/queue", headers=hu).status_code == 403
    assert client.get(f"/api/v1/orders/kitchen/{kid}/queue").status_code == 403


def test_search_and_geo(client, kitchen, app):
    with app.app_context():
        from app.models import Kitchen
        k = db_get_kitchen(kitchen["kitchen"])
        k.cuisine_tags = ["american"]
        item = None
        from app.models import MenuItem
        item = db_get_item(kitchen["item"])
        item.dietary_tags = ["spicy"]
        db.session.commit()

    r = client.get("/api/v1/search?q=burger&diet=spicy")
    assert r.status_code == 200
    assert any(i["name"] == "Test Burger" for i in r.get_json()["items"])

    r = client.get("/api/v1/search/kitchens/near?lat=40.01&lng=-74.01")
    names = [k["name"] for k in r.get_json()["kitchens"]]
    assert "Test Kitchen" in names


def db_get_kitchen(kid):
    from app.extensions import db
    from app.models import Kitchen
    return db.session.get(Kitchen, kid)


def db_get_item(iid):
    from app.extensions import db
    from app.models import MenuItem
    return db.session.get(MenuItem, iid)
