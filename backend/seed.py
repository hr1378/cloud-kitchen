"""Seed demo data: brands, kitchens, menus, and sample orders.

Re-runnable: skips brands/kitchens that already exist by slug, and only seeds
sample orders when the orders table is empty.
"""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import random

from sqlalchemy import func, select

from app import create_app
from app.extensions import db
from app.models import (
    Brand, DeliveryPartner, ItemOption, ItemOptionGroup, Kitchen, MenuCategory,
    MenuItem, Order, OrderEvent, User,
)
from werkzeug.security import generate_password_hash

from app.services import order_service



def add_menu(kitchen, categories):
    for ci, (cname, items) in enumerate(categories):
        cat = MenuCategory(kitchen_id=kitchen.id, name=cname, sort_order=ci)
        db.session.add(cat)
        db.session.flush()
        for spec in items:
            item = MenuItem(
                kitchen_id=kitchen.id, category_id=cat.id,
                name=spec["name"], description=spec.get("desc"),
                price=Decimal(spec["price"]), prep_time_minutes=spec.get("prep", 15),
                daily_stock_limit=spec.get("stock"), image_url=spec.get("img"),
            )
            db.session.add(item)
            db.session.flush()
            for gi, g in enumerate(spec.get("groups", [])):
                grp = ItemOptionGroup(
                    item_id=item.id, name=g["name"],
                    min_select=g.get("min", 0), max_select=g.get("max", 1),
                    sort_order=gi,
                )
                db.session.add(grp)
                db.session.flush()
                for oi, (oname, delta) in enumerate(g.get("options", [])):
                    db.session.add(ItemOption(
                        group_id=grp.id, name=oname,
                        price_delta=Decimal(delta), sort_order=oi,
                    ))


def seed_catalog(app):
    with app.app_context():
        created = []

        def kitchen(brand_slug, name, slug, **kw):
            brand = db.session.scalar(select(Brand).where(Brand.slug == brand_slug))
            if db.session.scalar(select(Kitchen).where(Kitchen.slug == slug)):
                return db.session.scalar(select(Kitchen).where(Kitchen.slug == slug))
            k = Kitchen(brand_id=brand.id, name=name, slug=slug, **kw)
            db.session.add(k)
            db.session.flush()
            created.append(k.name)
            return k

        # ---- existing demo brands (created on first run) ----
        if not db.session.scalar(select(Brand).limit(1)):
            db.session.add_all([
                Brand(name="Urban Bites", slug="urban-bites"),
                Brand(name="Green Bowl Co", slug="green-bowl"),
            ])
            db.session.flush()

        # ---- NEW brands ----
        new_brands = [
            ("Tokyo Lane", "tokyo-lane"),
            ("Nonna's Kitchen", "nonnas-kitchen"),
            ("Smokey J's BBQ", "smokey-js-bbq"),
            ("Verde Taqueria", "verde-taqueria"),
        ]
        for name, slug in new_brands:
            if not db.session.scalar(select(Brand).where(Brand.slug == slug)):
                db.session.add(Brand(name=name, slug=slug))
                created.append(f"brand:{name}")
        db.session.flush()

        # ---- original demo kitchens (Urban Bites / Green Bowl) ----
        k_downtown = kitchen("urban-bites", "Downtown Kitchen", "downtown-kitchen",
            address="123 Main St, Springfield", latitude=40.01, longitude=-105.27,
            is_open=True, max_concurrent_orders=12, avg_prep_minutes=20,
            delivery_fee=Decimal("2.99"), min_order_amount=Decimal("10.00"))
        k_riverside = kitchen("urban-bites", "Riverside Kitchen", "riverside-kitchen",
            address="45 River Rd, Springfield", is_open=True,
            max_concurrent_orders=8, avg_prep_minutes=25,
            delivery_fee=Decimal("3.49"), min_order_amount=Decimal("12.00"))
        k_salad = kitchen("green-bowl", "Salad Central", "salad-central",
            address="9 Garden Ave, Springfield", is_open=True,
            max_concurrent_orders=15, avg_prep_minutes=15,
            delivery_fee=Decimal("1.99"), min_order_amount=Decimal("8.00"))

        # ---- NEW kitchens ----
        k_tokyo1 = kitchen("tokyo-lane", "Tokyo Lane — Central", "tokyo-lane-central",
            address="210 Sakura Blvd, Springfield", latitude=40.02, longitude=-105.26,
            is_open=True, max_concurrent_orders=10, avg_prep_minutes=18,
            delivery_fee=Decimal("2.49"), min_order_amount=Decimal("10.00"))
        k_tokyo2 = kitchen("tokyo-lane", "Tokyo Lane — Eastside", "tokyo-lane-eastside",
            address="88 Neon Way, Springfield", is_open=True,
            max_concurrent_orders=6, avg_prep_minutes=22,
            delivery_fee=Decimal("2.99"), min_order_amount=Decimal("12.00"))
        k_nonna = kitchen("nonnas-kitchen", "Nonna's — Downtown", "nonnas-downtown",
            address="15 Olive St, Springfield", is_open=True,
            max_concurrent_orders=9, avg_prep_minutes=25,
            delivery_fee=Decimal("3.99"), min_order_amount=Decimal("15.00"))
        k_bbq = kitchen("smokey-js-bbq", "Smokey J's — Riverside", "smokey-js-riverside",
            address="402 Smokehouse Rd, Springfield", is_open=True,
            max_concurrent_orders=7, avg_prep_minutes=30,
            delivery_fee=Decimal("4.49"), min_order_amount=Decimal("18.00"))
        k_taco = kitchen("verde-taqueria", "Verde Taqueria — Main", "verde-main",
            address="77 Cantina Ave, Springfield", is_open=True,
            max_concurrent_orders=12, avg_prep_minutes=14,
            delivery_fee=Decimal("1.99"), min_order_amount=Decimal("8.00"))
        k_taco2 = kitchen("verde-taqueria", "Verde Taqueria — North", "verde-north",
            address="301 Agave St, Springfield", is_open=True,
            max_concurrent_orders=8, avg_prep_minutes=16,
            delivery_fee=Decimal("2.49"), min_order_amount=Decimal("8.00"))
        k_nonna2 = kitchen("nonnas-kitchen", "Nonna's — West End", "nonnas-westend",
            address="640 Vine St, Springfield", is_open=True,
            max_concurrent_orders=8, avg_prep_minutes=28,
            delivery_fee=Decimal("3.49"), min_order_amount=Decimal("15.00"))

        # ---- menus ----
        burger_groups = [{
            "name": "Patty", "min": 1, "max": 1,
            "options": [("Single", "0.00"), ("Double", "3.50"), ("Triple", "6.00")],
        }, {
            "name": "Add-ons", "min": 0, "max": 3,
            "options": [("Cheese", "1.00"), ("Bacon", "2.00"), ("Avocado", "2.50"), ("Fried Egg", "1.50")],
        }, {
            "name": "Sauce", "min": 1, "max": 1,
            "options": [("Classic", "0.00"), ("Spicy", "0.00"), ("Garlic", "0.50")],
        }]

        if not db.session.scalar(select(MenuCategory).where(MenuCategory.kitchen_id == k_downtown.id)):
            add_menu(k_downtown, [
                ("Burgers", [
                    {"name": "Classic Burger", "desc": "Beef patty, lettuce, tomato", "price": "9.99", "groups": burger_groups, "stock": 50},
                    {"name": "Crispy Chicken Burger", "desc": "Buttermilk fried chicken", "price": "10.99", "prep": 18},
                ]),
                ("Sides", [
                    {"name": "Fries", "price": "3.49"},
                    {"name": "Onion Rings", "price": "4.29"},
                    {"name": "Coleslaw", "price": "2.99"},
                ]),
                ("Drinks", [
                    {"name": "Soda", "price": "1.99"},
                    {"name": "Iced Tea", "price": "2.49"},
                    {"name": "Milkshake", "price": "4.99"},
                ]),
            ])
            created.append(f"menu:{k_downtown.name}")

        if not db.session.scalar(select(MenuCategory).where(MenuCategory.kitchen_id == k_riverside.id)):
            add_menu(k_riverside, [
                ("Pasta", [
                    {"name": "Margherita Pasta", "price": "11.99"},
                    {"name": "Pesto Penne", "price": "12.99"},
                ]),
                ("Pizza", [
                    {"name": "Margherita Pizza", "price": "13.99", "prep": 22},
                ]),
            ])
            created.append(f"menu:{k_riverside.name}")

        if not db.session.scalar(select(MenuCategory).where(MenuCategory.kitchen_id == k_salad.id)):
            add_menu(k_salad, [
                ("Bowls", [
                    {"name": "Harvest Bowl", "desc": "Quinoa, roasted veg, tahini", "price": "10.49", "prep": 12},
                    {"name": "Protein Power Bowl", "price": "12.99", "prep": 14},
                ]),
                ("Salads", [
                    {"name": "Caesar Salad", "price": "8.99"},
                    {"name": "Greek Salad", "price": "9.49"},
                ]),
            ])
            created.append(f"menu:{k_salad.name}")

        ramen_groups = [{
            "name": "Noodles", "min": 1, "max": 1,
            "options": [("Regular", "0.00"), ("Large (+50%)", "2.00")],
        }, {
            "name": "Toppings", "min": 0, "max": 4,
            "options": [("Chashu Pork", "3.00"), ("Soft Egg", "1.50"), ("Corn", "0.75"),
                        ("Bamboo Shoots", "0.75"), ("Nori", "0.50"), ("Scallion", "0.50")],
        }, {
            "name": "Spice Level", "min": 1, "max": 1,
            "options": [("Mild", "0.00"), ("Medium", "0.00"), ("Hot", "0.00"), ("Extra Hot", "0.50")],
        }]

        if not db.session.scalar(select(MenuCategory).where(MenuCategory.kitchen_id == k_tokyo1.id)):
            add_menu(k_tokyo1, [
                ("Ramen", [
                    {"name": "Tonkotsu Ramen", "desc": "Pork broth, chashu, ajitama egg", "price": "14.99", "prep": 20, "groups": ramen_groups, "stock": 40},
                    {"name": "Shoyu Ramen", "desc": "Soy sauce broth, chicken, bamboo", "price": "13.99", "prep": 18, "groups": ramen_groups},
                    {"name": "Spicy Miso Ramen", "desc": "Miso broth, chili oil, corn", "price": "15.49", "prep": 20, "groups": ramen_groups, "stock": 25},
                ]),
                ("Rice & Small Plates", [
                    {"name": "Teriyaki Chicken Rice", "price": "11.99", "prep": 15},
                    {"name": "Gyoza (6pc)", "price": "6.49", "prep": 12},
                    {"name": "Edamame", "price": "3.99"},
                ]),
                ("Drinks & Desserts", [
                    {"name": "Japanese Iced Tea", "price": "2.49"},
                    {"name": "Melon Soda", "price": "3.49"},
                    {"name": "Mochi Ice Cream", "price": "4.99", "stock": 20},
                ]),
            ])
            created.append(f"menu:{k_tokyo1.name}")

        if not db.session.scalar(select(MenuCategory).where(MenuCategory.kitchen_id == k_tokyo2.id)):
            add_menu(k_tokyo2, [
                ("Bowls", [
                    {"name": "Chicken Katsu Curry", "price": "13.49", "prep": 20},
                    {"name": "Salmon Donburi", "price": "15.99", "prep": 16},
                    {"name": "Veggie Teriyaki Bowl", "price": "11.99", "prep": 14},
                ]),
                ("Noodles", [
                    {"name": "Yakisoba", "price": "10.99", "prep": 15},
                    {"name": "Cold Soba", "price": "9.99", "prep": 12},
                ]),
                ("Sides", [
                    {"name": "Karaage Chicken", "price": "7.49"},
                    {"name": "Seaweed Salad", "price": "4.49"},
                ]),
            ])
            created.append(f"menu:{k_tokyo2.name}")

        pasta_groups = [{
            "name": "Protein", "min": 1, "max": 1,
            "options": [("No Protein", "-0.00"), ("Grilled Chicken", "3.00"),
                        ("Meatballs", "3.50"), ("Shrimp", "4.00"), ("Crispy Tofu", "2.50")],
        }, {
            "name": "Extras", "min": 0, "max": 3,
            "options": [("Extra Parmigiano", "1.50"), ("Truffle Oil", "2.00"),
                        ("Chili Flakes", "0.00"), ("Garlic Bread", "2.99")],
        }]

        if not db.session.scalar(select(MenuCategory).where(MenuCategory.kitchen_id == k_nonna.id)):
            add_menu(k_nonna, [
                ("Pasta", [
                    {"name": "Spaghetti Bolognese", "desc": "Slow-simmered beef ragu", "price": "13.99", "prep": 20, "groups": pasta_groups},
                    {"name": "Fettuccine Alfredo", "price": "12.99", "prep": 18, "groups": pasta_groups},
                    {"name": "Penne Arrabbiata", "desc": "Spicy tomato, garlic, parsley", "price": "11.99", "prep": 16, "groups": pasta_groups},
                    {"name": "Seafood Linguine", "price": "16.99", "prep": 22, "groups": pasta_groups, "stock": 20},
                ]),
                ("Pizza", [
                    {"name": "Margherita", "price": "12.99", "prep": 22},
                    {"name": "Quattro Formaggi", "price": "14.99", "prep": 24},
                    {"name": "Diavola (Spicy Salami)", "price": "15.49", "prep": 24},
                ]),
                ("Dolci", [
                    {"name": "Tiramisu", "price": "6.99"},
                    {"name": "Panna Cotta", "price": "5.99"},
                    {"name": "Cannoli (2pc)", "price": "5.49"},
                ]),
                ("Antipasti", [
                    {"name": "Bruschetta", "price": "7.99"},
                    {"name": "Caprese Salad", "price": "9.99"},
                    {"name": "Arancini (3pc)", "price": "8.49"},
                ]),
            ])
            created.append(f"menu:{k_nonna.name}")

        if not db.session.scalar(select(MenuCategory).where(MenuCategory.kitchen_id == k_bbq.id)):
            add_menu(k_bbq, [
                ("Smoked Meats", [
                    {"name": "Brisket Plate", "desc": "12hr smoked, house rub", "price": "18.99", "prep": 5, "stock": 30},
                    {"name": "Pulled Pork Sandwich", "price": "12.99", "prep": 5},
                    {"name": "Ribs Half Rack", "price": "21.99", "prep": 5, "stock": 15},
                    {"name": "Smoked Turkey Breast", "price": "14.99", "prep": 5},
                ]),
                ("BBQ Sides", [
                    {"name": "Mac & Cheese", "price": "5.49"},
                    {"name": "Coleslaw", "price": "3.99"},
                    {"name": "Baked Beans", "price": "4.49"},
                    {"name": "Cornbread", "price": "3.49"},
                    {"name": "Potato Salad", "price": "4.99"},
                ]),
                ("Desserts", [
                    {"name": "Peach Cobbler", "price": "5.99"},
                    {"name": "Banana Pudding", "price": "5.49"},
                ]),
            ])
            created.append(f"menu:{k_bbq.name}")

        taco_groups = [{
            "name": "Shell", "min": 1, "max": 1,
            "options": [("Corn Tortilla", "0.00"), ("Flour Tortilla", "0.50"), ("Crispy Shell", "0.75")],
        }, {
            "name": "Protein", "min": 1, "max": 1,
            "options": [("Chicken", "0.00"), ("Al Pastor", "0.00"), ("Carnitas", "1.00"), ("Veggie", "-1.00")],
        }, {
            "name": "Salsa", "min": 1, "max": 2,
            "options": [("Salsa Verde", "0.00"), ("Roja", "0.00"), ("Pico de Gallo", "0.00"), ("Habanero", "0.50")],
        }]

        if not db.session.scalar(select(MenuCategory).where(MenuCategory.kitchen_id == k_taco.id)):
            add_menu(k_taco, [
                ("Tacos", [
                    {"name": "Street Tacos (3pc)", "desc": "Onion, cilantro, lime", "price": "9.99", "prep": 12, "groups": taco_groups},
                    {"name": "Burrito", "price": "11.49", "prep": 14, "groups": taco_groups},
                    {"name": "Quesabirria", "price": "13.99", "prep": 16, "groups": taco_groups, "stock": 30},
                ]),
                ("Bowls", [
                    {"name": "Burrito Bowl", "price": "10.99", "prep": 12},
                    {"name": "Nachos Supremos", "price": "12.49", "prep": 14},
                ]),
                ("Extras", [
                    {"name": "Guacamole", "price": "4.99"},
                    {"name": "Chips & Salsa", "price": "4.49"},
                    {"name": "Elote Cup", "price": "4.99"},
                    {"name": "Churros (4pc)", "price": "5.99"},
                ]),
            ])
            created.append(f"menu:{k_taco.name}")

        if not db.session.scalar(select(MenuCategory).where(MenuCategory.kitchen_id == k_taco2.id)):
            add_menu(k_taco2, [
                ("Tacos", [
                    {"name": "Street Tacos (3pc)", "price": "9.49", "prep": 12, "groups": taco_groups},
                    {"name": "Carne Asada Burrito", "price": "12.99", "prep": 15},
                ]),
                ("Breakfast", [
                    {"name": "Chorizo Breakfast Burrito", "price": "10.99", "prep": 14},
                    {"name": "Huevos Rancheros", "price": "11.49", "prep": 16},
                ]),
                ("Drinks", [
                    {"name": "Horchata", "price": "3.49"},
                    {"name": "Jamaica Agua Fresca", "price": "3.99"},
                ]),
            ])
            created.append(f"menu:{k_taco2.name}")

        if not db.session.scalar(select(MenuCategory).where(MenuCategory.kitchen_id == k_nonna2.id)):
            add_menu(k_nonna2, [
                ("Pasta", [
                    {"name": "Lasagna della Casa", "price": "14.99", "prep": 25},
                    {"name": "Ravioli di Ricotta", "price": "13.49", "prep": 20},
                    {"name": "Cacio e Pepe", "price": "12.49", "prep": 18},
                ]),
                ("Pizza & Salad", [
                    {"name": "Prosciutto e Rucola", "price": "16.99", "prep": 24},
                    {"name": "Insalata Caesar", "price": "9.99"},
                ]),
            ])
            created.append(f"menu:{k_nonna2.name}")

        db.session.commit()
        return created


def seed_orders(app):
    """Create sample orders in various lifecycle states via the real service."""
    with app.app_context():
        existing = db.session.scalar(select(func.count(Order.id))) or 0
        if existing >= 12:
            print("enough orders already exist — skipping sample orders")
            return

        kitchens = list(db.session.scalars(select(Kitchen)))
        rng = random.Random(42)
        customers = ["cust-ana", "cust-bob", "cust-cy", "cust-dana", "cust-eve",
                     "cust-farid", "cust-gus", "cust-hana", "cust-ivan", "guest-x"]
        addresses = [
            {"line1": "12 Maple Dr", "city": "Springfield", "zip": "01101"},
            {"line1": "88 River View", "apt": "4B", "city": "Springfield", "zip": "01103"},
            {"line1": "301 Campus Way", "city": "Springfield", "zip": "01105"},
            {"line1": "7 Beacon Hill Rd", "city": "Springfield", "zip": "01108"},
        ]

        # Plan: (kitchen_slug, target_status_path, days_ago, notes)
        # target paths end at a status; intermediate transitions are applied.
        plans = [
            ("downtown-kitchen", ["CONFIRMED", "PREPARING", "READY", "OUT_FOR_DELIVERY", "DELIVERED"], 0),
            ("downtown-kitchen", ["CONFIRMED", "PREPARING", "READY", "OUT_FOR_DELIVERY", "DELIVERED"], 1),
            ("riverside-kitchen", ["CONFIRMED", "PREPARING", "READY", "OUT_FOR_DELIVERY", "DELIVERED"], 2),
            ("salad-central", ["CONFIRMED", "PREPARING", "READY", "OUT_FOR_DELIVERY"], 0),
            ("tokyo-lane-central", ["CONFIRMED", "PREPARING"], 0),
            ("nonnas-downtown", ["CONFIRMED"], 0),
            ("verde-main", ["CONFIRMED", "PREPARING", "READY"], 1),
            ("smokey-js-riverside", [], 0),
            ("tokyo-lane-eastside", ["CANCELLED"], 3),
            ("verde-north", ["CONFIRMED", "PREPARING", "READY", "OUT_FOR_DELIVERY", "DELIVERED"], 4),
        ]

        for kslug, path, days_ago in plans:
            kitchen = next((k for k in kitchens if k.slug == kslug), None)
            if kitchen is None:
                continue

            # pick 1-3 random available items from this kitchen
            items = list(db.session.scalars(
                select(MenuItem).where(
                    MenuItem.kitchen_id == kitchen.id, MenuItem.is_available.is_(True)
                )
            ))
            if not items:
                continue
            picks = rng.sample(items, min(len(items), rng.randint(1, 3)))
            lines = []
            for it in picks:
                line = {"menu_item_id": it.id, "quantity": rng.randint(1, 2)}
                # satisfy required single-select groups with first option
                for g in it.option_groups:
                    if g.min_select > 0:
                        line.setdefault("options", []).append(
                            {"group_id": g.id, "option_id": g.options[0].id}
                        )
                lines.append(line)

            created_at = datetime.now(timezone.utc) - timedelta(days=days_ago, hours=rng.randint(8, 20))
            try:
                order = order_service.create_order(
                    kitchen_id=kitchen.id,
                    customer_ref=rng.choice(customers),
                    lines=lines,
                    delivery_address=rng.choice(addresses),
                    delivery_notes=rng.choice([None, "Ring doorbell", "Leave at door", "Call on arrival"]),
                )
            except order_service.OrderError as e:
                print(f"  skip order for {kslug}: {e.message}")
                continue

            # Backdate order + its events/payment
            for ev in order.events:
                ev.created_at = created_at + timedelta(minutes=rng.randint(0, 5))
                ev.updated_at = ev.created_at
            order.created_at = created_at
            order.updated_at = created_at
            if order.payment:
                order.payment.created_at = created_at
                order.payment.updated_at = created_at
            db.session.flush()

            # Walk the state machine, spacing events over time
            for i, target in enumerate(path):
                try:
                    order_service.transition_order(
                        order.id, target,
                        actor="kitchen:seed" if target != "CANCELLED" else "customer",
                        note="seeded" if target == "CANCELLED" else None,
                    )
                except order_service.OrderError as e:
                    print(f"  transition {order.order_number} -> {target}: {e.message}")
                    break
                # spread timestamps: each hop ~8-15 min after the previous
                hop_time = created_at + timedelta(minutes=8 * (i + 1) + rng.randint(0, 5))
                last_ev = db.session.scalar(
                    select(OrderEvent).where(OrderEvent.order_id == order.id)
                    .order_by(OrderEvent.id.desc()).limit(1)
                )
                if last_ev:
                    last_ev.created_at = hop_time
                    last_ev.updated_at = hop_time
                order.status = target
                order.updated_at = hop_time
                if target == "DELIVERED":
                    order.estimated_ready_at = created_at + timedelta(minutes=30)
            db.session.commit()
            print(f"  order {order.order_number} [{kitchen.name}] -> {order.status}")


# keyword (substring, lowercase) -> image file under /static/food/
IMAGE_MAP = [
    ("ramen", "ramen"), ("burger", "burger"), ("fries", "fries"), ("fry", "fries"),
    ("onion rings", "fries"), ("soda", "drink"), ("iced tea", "drink"), ("drink", "drink"),
    ("horchata", "drink"), ("agua fresca", "drink"), ("melon soda", "drink"),
    ("milkshake", "milkshake"), ("shake", "milkshake"),
    ("pizza", "pizza"), ("pasta", "pasta"), ("penne", "pasta"), ("linguine", "pasta"),
    ("alfredo", "pasta"), ("lasagna", "pasta"), ("ravioli", "pasta"), ("cacio", "pasta"),
    ("spaghetti", "pasta"), ("tacos", "taco"), ("taco", "taco"), ("burrito", "burrito"),
    ("quesabirria", "taco"), ("salad", "salad"), ("caesar", "salad"), ("greek", "salad"),
    ("harvest", "bowl"), ("power bowl", "bowl"), ("bowl", "bowl"), ("poke", "bowl"),
    ("sushi", "japanese"), ("teriyaki", "japanese"), ("donburi", "japanese"),
    ("katsu", "japanese"), ("curry", "japanese"), ("gyoza", "japanese"), ("edamame", "japanese"),
    ("mochi", "dessert"), ("brisket", "bbq"), ("ribs", "bbq"), ("pulled pork", "bbq"),
    ("bbq", "bbq"), ("smoked", "bbq"), ("sandwich", "sandwich"), ("club", "sandwich"),
    ("tiramisu", "dessert"), ("panna cotta", "dessert"), ("cannoli", "dessert"),
    ("cobbler", "dessert"), ("pudding", "dessert"), ("churros", "dessert"),
    ("ice cream", "dessert"), ("gelato", "dessert"), ("dessert", "dessert"),
    ("coffee", "coffee"), ("espresso", "coffee"), ("latte", "coffee"),
    ("croissant", "pastry"), ("pastry", "pastry"), ("danish", "pastry"),
]


def image_for(name: str) -> str | None:
    n = name.lower()
    for kw, img in IMAGE_MAP:
        if kw in n:
            return f"/static/food/{img}.svg"
    return "/static/food/plate.svg"


def backfill_images():
    """Assign image_url to items that don't have one (idempotent)."""
    items = db.session.scalars(select(MenuItem).where(MenuItem.image_url.is_(None)))
    n = 0
    for it in items:
        it.image_url = image_for(it.name)
        n += 1
    if n:
        db.session.commit()
    return n


DEMO_USERS = [
    # (email, password, role) — demo accounts for RBAC; change before real use
    ("admin@cloudkitchen.dev", "admin12345", "admin"),
    ("kitchen@cloudkitchen.dev", "kitchen12345", "kitchen_operator"),
    ("partner@cloudkitchen.dev", "partner12345", "delivery_partner"),
    ("customer@cloudkitchen.dev", "customer12345", "customer"),
]


def seed_users(app):
    """Create demo role accounts + a delivery partner profile (idempotent)."""
    created = []
    with app.app_context():
        for email, password, role in DEMO_USERS:
            if db.session.scalar(select(User).where(User.email == email)):
                continue
            user = User(email=email, password_hash=generate_password_hash(password), role=role)
            db.session.add(user)
            db.session.flush()
            created.append(email)
        # partner profile linked to the delivery_partner demo user
        pu = db.session.scalar(select(User).where(User.email == "partner@cloudkitchen.dev"))
        if pu and db.session.scalar(select(DeliveryPartner).where(DeliveryPartner.user_id == pu.id)) is None:
            db.session.add(DeliveryPartner(
                user_id=pu.id, name="Demo Courier", phone="+1-555-0100",
                vehicle="e-bike", max_concurrent_deliveries=3,
            ))
        db.session.commit()
    return created


def main():
    app = create_app()
    created = seed_catalog(app)
    print("catalog:", ", ".join(created) if created else "nothing new")
    users = seed_users(app)
    if users:
        print("users:", ", ".join(users))
    with app.app_context():
        n = backfill_images()
    if n:
        print(f"images: set {n} item images")
    seed_orders(app)


if __name__ == "__main__":
    main()
