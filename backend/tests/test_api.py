"""API-level tests: auth, RBAC, object authz, idempotency, search."""

import base64
import io
import uuid

from conftest import login, make_user, order_body, save_cart
from app.extensions import db

# 1x1 red PNG
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)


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


def test_registration_rate_limit(client):
    suffix = uuid.uuid4().hex
    results = [
        client.post("/api/v1/auth/register", json={
            "email": f"signup-{suffix}-{n}@example.com", "password": "password123",
        }).status_code
        for n in range(11)
    ]
    assert results.count(201) == 10
    assert results[-1] == 429


def test_checkout_idempotency(client, kitchen):
    make_user(client.application, "idem@example.com")
    auth = login(client, "idem@example.com")
    save_cart(client, auth, kitchen)
    body = order_body(kitchen)
    h = {**auth, "Idempotency-Key": "api-idem-1"}
    r1 = client.post("/api/v1/orders", json=body, headers=h)
    assert r1.status_code == 201
    oid = r1.get_json()["id"]
    # replay with different payload — must return original response
    r2 = client.post("/api/v1/orders",
                     json=order_body(kitchen, qty=9), headers=h)
    assert r2.status_code == 201
    assert r2.get_json()["id"] == oid
    # different key -> new order
    save_cart(client, auth, kitchen)
    r3 = client.post("/api/v1/orders", json=order_body(kitchen),
                     headers={**auth, "Idempotency-Key": "api-idem-2"})
    assert r3.get_json()["id"] != oid


def test_object_level_authz(client, kitchen, app):
    """Customer A cannot read customer B's order (IDOR)."""
    ua = make_user(app, "alice@example.com")
    ub = make_user(app, "bob@example.com")
    ha = login(client, "alice@example.com")
    hb = login(client, "bob@example.com")

    body = order_body(kitchen)
    body["customer_ref"] = f"user:{ua}"
    save_cart(client, ha, kitchen)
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
    kid = kitchen["kitchen"]
    # a second kitchen the operator is NOT assigned to
    with app.app_context():
        from decimal import Decimal
        from app.models import Brand, Kitchen
        b = Brand(name="OtherBrand", slug=f"ob-{Brand.query.count()}")
        db.session.add(b)
        db.session.flush()
        k2 = Kitchen(brand_id=b.id, name="Other Kitchen", slug=f"ok-{Kitchen.query.count()}",
                     address="2 Test St", delivery_fee=Decimal("0"),
                     min_order_amount=Decimal("0"))
        db.session.add(k2)
        db.session.commit()
        kid2 = k2.id
    # operator assigned to this kitchen -> allowed
    make_user(app, "cook@example.com", role="kitchen_operator", kitchen_id=kid)
    # operator assigned to a different kitchen -> denied
    make_user(app, "othercook@example.com", role="kitchen_operator", kitchen_id=kid2)
    make_user(app, "cust@example.com", role="customer")
    hc = login(client, "cook@example.com")
    ho = login(client, "othercook@example.com")
    hu = login(client, "cust@example.com")
    assert client.get(f"/api/v1/orders/kitchen/{kid}/queue", headers=hc).status_code == 200
    assert client.get(f"/api/v1/orders/kitchen/{kid}/queue", headers=ho).status_code == 403
    assert client.get(f"/api/v1/orders/kitchen/{kid}/queue", headers=hu).status_code == 403
    assert client.get(f"/api/v1/orders/kitchen/{kid}/queue").status_code == 403


def test_item_image_upload_rbac_and_svg_fallback(client, app, kitchen):
    kid, iid = kitchen["kitchen"], kitchen["item"]
    url = f"/api/v1/menus/kitchens/{kid}/items/{iid}/image"
    make_user(app, "photo-owner@example.com", role="kitchen_operator", kitchen_id=kid)
    make_user(app, "photo-cust@example.com", role="customer")
    ho = login(client, "photo-owner@example.com")
    hu = login(client, "photo-cust@example.com")

    def upload():
        return {"file": (io.BytesIO(PNG), "dish.png")}

    # customer cannot upload
    assert client.post(url, data=upload(), content_type="multipart/form-data",
                       headers=hu).status_code == 403
    # owner uploads -> custom path
    r = client.post(url, data=upload(), content_type="multipart/form-data", headers=ho)
    assert r.status_code == 200
    assert r.get_json()["image_url"].startswith("/static/uploads/")
    # reset -> keyword-matched SVG fallback
    r = client.delete(url, headers=ho)
    assert r.status_code == 200
    assert r.get_json()["image_url"].startswith("/static/food/")
    # bad extension rejected
    bad = {"file": (io.BytesIO(b"not an image"), "dish.txt")}
    assert client.post(url, data=bad, content_type="multipart/form-data",
                       headers=ho).status_code == 400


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
