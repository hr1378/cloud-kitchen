"""Infer dietary/allergen tags and cuisine tags from item names/descriptions.

Used by the seed backfill and available to the chatbot/recommender so tag-based
features (diet filter, recommendations) work even on menus that were seeded
before tags existed.
"""

import re

# Terms that indicate animal protein — if present, item is NOT vegetarian.
MEAT_TERMS = (
    "chicken", "beef", "pork", "bacon", "steak", "salmon", "shrimp", "tuna",
    "chorizo", "carnitas", "al pastor", "brisket", "turkey", "meatball",
    "ham", "sausage", "chashu", "katsu", "ribs", "bolognese", "pepperoni",
    "salami", "fish", "seafood", "prosciutto", "anchov", "calamari",
    "crab", "lobster", "scallop", "pastrami", "pepperoni",
)

# Name/description hints that an item is vegetarian-friendly.
VEG_HINTS = (
    "veggie", "vegetable", "tofu", "portobello", "falafel", "hummus",
    "caprese", "bruschetta", "margherita", "alfredo", "pesto", "edamame",
    "seaweed", "harvest", "greek salad", "caesar", "coleslaw", "cornbread",
    "mac & cheese", "mac and cheese", "baked beans", "potato salad",
    "peach cobbler", "banana pudding", "tiramisu", "panna cotta",
    "cannoli", "mochi", "churros", "guacamole", "chips & salsa", "salsa",
    "elote", "horchata", "soda", "iced tea", "coffee", "lemonade",
    "onion rings", "fries", "rice", "noodle", "pasta", "gnocchi",
    "eggplant", "cauliflower", "mushroom", "spinach", "avocado",
)

# Vegan = vegetarian minus obvious dairy/egg/honey items.
NON_VEGAN_HINTS = (
    "cheese", "mozzarella", "parmesan", "parmigiano", "ricotta", "feta",
    "cream", "alfredo", "butter", "milk", "egg", "honey", "yogurt",
    "tiramisu", "panna cotta", "cannoli", "ice cream", "milkshake",
    "cheesecake", "bruschetta", "caprese", "mac & cheese", "mac and cheese",
    "quesadilla", "burrito", "pizza", "calzone", "focaccia",
)

SPICY_HINTS = ("spicy", "arrabbiata", "diavola", "habanero", "chili", "hot sauce", "sriracha")
HEALTHY_HINTS = ("salad", "bowl", "grilled", "quinoa", "veggie", "vegetable", "protein power")
GF_HINTS = ("gluten", "rice", "salad", "grilled", "bowl", "steak", "salmon", "shrimp", "eggs")


def infer_dietary_tags(name: str, description: str | None = None) -> list[str]:
    """Best-effort dietary tags from free text. Conservative: only adds a tag
    when the evidence is fairly clear."""
    text = f"{name} {description or ''}".lower()
    tags: list[str] = []

    has_meat = any(t in text for t in MEAT_TERMS)
    has_veg_hint = any(t in text for t in VEG_HINTS)

    if has_veg_hint and not has_meat:
        tags.append("vegetarian")
        if not any(t in text for t in NON_VEGAN_HINTS):
            tags.append("vegan")
    if any(t in text for t in SPICY_HINTS):
        tags.append("spicy")
    if any(t in text for t in HEALTHY_HINTS) and not has_meat:
        tags.append("healthy")
    if any(t in text for t in GF_HINTS) and not any(
            t in text for t in ("pasta", "noodle", "bread", "bun", "tortilla", "wrapp", "fried", "pizza", "crouton", "soy sauce")):
        tags.append("gluten-free")

    return tags


# Kitchen cuisine tags inferred from slug when not set explicitly.
CUISINE_BY_SLUG = {
    "downtown-kitchen": ["burgers", "american"],
    "riverside-kitchen": ["italian", "pasta", "pizza"],
    "salad-central": ["healthy", "salads", "bowls", "vegetarian"],
    "tokyo-lane-central": ["japanese", "ramen", "sushi"],
    "tokyo-lane-eastside": ["japanese", "bowls", "noodles"],
    "nonnas-downtown": ["italian", "pasta", "pizza"],
    "nonnas-westend": ["italian", "pasta", "pizza"],
    "smokey-js-riverside": ["bbq", "american", "smoked"],
    "verde-main": ["mexican", "tacos", "burritos"],
    "verde-north": ["mexican", "tacos", "breakfast"],
}
