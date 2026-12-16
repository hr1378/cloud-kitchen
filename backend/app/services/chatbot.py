"""Menu recommender chatbot — rule-based intent detection + scoring.

No LLM dependency: matches user text against menu item names, descriptions,
dietary tags and kitchen cuisine tags. Good enough for demo; swap the
scoring core for an embedding/LLM ranker later without changing the API.
"""

import re

from sqlalchemy import select

from ..extensions import db
from ..models import Kitchen, MenuItem
from ..api.v1.serializers import item_json, kitchen_json
from . import food_images
from .dietary import infer_dietary_tags

GREETING = (
    "Hi there! I'm the Cloud Kitchen assistant. I can recommend dishes "
    "across all our restaurants — tell me what you're craving, your diet, "
    "or a budget, e.g. \"vegetarian\", \"something spicy\", or \"cheap & fast\"."
)

HELP = (
    "I recommend dishes from our partner kitchens. Try asking things like:\n"
    "• \"I'm hungry, what should I eat?\"\n"
    "• \"Something vegetarian under $15\"\n"
    "• \"Quick lunch ideas\"\n"
    "• \"I want sushi / pizza / tacos\"\n"
    "• \"Healthy options\"\n"
    "Or just say hi and I'll surprise you!"
)

FALLBACK = (
    "Hmm, I couldn't quite parse that. I mainly recommend food — "
    "try \"recommend something\", \"vegetarian\", \"spicy\", \"cheap\", or \"fast\"."
)

QUICK_PROMPTS = [
    "I'm hungry — recommend something",
    "Vegetarian options",
    "Something spicy",
    "Cheap & fast lunch",
    "Healthy picks",
]

# keyword -> (item_text_boost, dietary_tag_match)
CUISINE_KEYWORDS = {
    "pizza": (("pizza",), ("italian",)),
    "burger": (("burger",), ("american",)),
    "sushi": (("sushi", "seafood", "fish"), ("japanese",)),
    "ramen": (("ramen", "noodle"), ("japanese", "soup")),
    "taco": (("taco",), ("mexican",)),
    "salad": (("salad", "bowl"), ("healthy",)),
    "pasta": (("pasta", "noodle"), ("italian",)),
    "curry": (("curry",), ("indian", "spicy")),
    "kebab": (("kebab",), ("middle eastern", "grill")),
    "steak": (("steak", "beef"), ("grill",)),
    "fried chicken": (("fried chicken", "chicken", "crispy"), ()),
    "chicken": (("chicken", "wings"), ()),
    "seafood": (("seafood", "shrimp", "fish", "salmon"), ()),
    "dessert": (("dessert", "cake", "sweet", "ice cream"), ()),
    "breakfast": (("breakfast", "eggs", "pancake"), ()),
}

DIETARY_KEYWORDS = {
    "vegetarian": ("vegetarian", "veg"),
    "vegan": ("vegan",),
    "gluten free": ("gluten-free", "gluten free"),
    "gluten-free": ("gluten-free", "gluten free"),
    "spicy": ("spicy", "hot"),
    "healthy": ("healthy", "salad", "bowl", "grilled"),
    "halal": ("halal",),
    "kosher": ("kosher",),
    "nut free": ("nut-free", "nut free"),
    "dairy free": ("dairy-free", "dairy free"),
}

GREETING_RE = re.compile(r"^(hi|hello|hey|yo|hiya|good (morning|afternoon|evening))\b", re.I)
HELP_RE = re.compile(r"\b(help|what can you do|how do you work|commands?)\b", re.I)
FOOD_INTENT_RE = re.compile(
    r"\b(recommend|suggest|hungry|craving|eat|food|dish|meal|lunch|dinner|breakfast|"
    r"snack|order|try|want|like|pick|idea|options?|drink|coffee|tea|soda|smoothie|"
    r"dessert|sweet|cake|cookie|brownie)\b", re.I)

DRINK_TERMS = ("drink", "beverage", "soda", "juice", "coffee", "tea", "shake",
               "smoothie", "beer", "wine", "cocktail", "espresso", "latte")
DESSERT_TERMS = ("dessert", "sweet", "cake", "cookie", "brownie", "ice cream",
                 "treat", "pastry")


def _tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9\-]+", text.lower())


def _budget_limit(text: str) -> float | None:
    m = re.search(r"\$\s*(\d+)", text) or re.search(r"under\s+(\d+)", text) or \
        re.search(r"less than\s+(\d+)", text)
    return float(m.group(1)) if m else None


def _score_item(item: MenuItem, kitchen: Kitchen, text: str,
                tokens: set[str]) -> tuple[float, list[str]]:
    score = 0.0
    reasons: list[str] = []
    hay = f"{item.name} {item.description or ''}".lower()
    # stored tags + inferred tags (covers menus seeded before tagging existed)
    tags = ({str(t).lower() for t in (item.dietary_tags or [])}
            | set(infer_dietary_tags(item.name, item.description)))
    cuisine_tags = {str(t).lower() for t in (kitchen.cuisine_tags or [])}

    # cuisine keyword matches against name/desc and kitchen tags
    for kw, (name_terms, tag_terms) in CUISINE_KEYWORDS.items():
        if kw in text:
            if any(t in hay for t in name_terms) or any(t in tags for t in name_terms):
                score += 5
                reasons.append(f"matches your '{kw}' craving")
            elif any(t in cuisine_tags or t in hay for t in tag_terms):
                score += 3
                reasons.append(f"{kitchen.name} does {kw}")

    for kw, tag_variants in DIETARY_KEYWORDS.items():
        if kw in text:
            if tags & set(tag_variants):
                score += 6
                reasons.append(f"{', '.join(sorted(tags & set(tag_variants)))}")
            else:
                score -= 4  # penalize non-matching dietary requests

    if re.search(r"\b(spicy|hot|fire)\b", text) and "spicy" in tags:
        score += 4
        reasons.append("spicy")
    if re.search(r"\b(healthy|light|fresh|salad)\b", text):
        if tags & {"healthy", "salad", "vegan", "vegetarian", "gluten-free"} or \
           any(t in hay for t in ("salad", "bowl", "grilled", "veggie")):
            score += 3
            reasons.append("light & healthy")

    if re.search(r"\b(cheap|budget|inexpensive|affordable)\b", text):
        score += max(0.0, 6 - float(item.price))
        reasons.append("easy on the wallet")
    if re.search(r"\b(expensive|splurge|fancy|best)\b", text):
        score += float(item.price)

    if re.search(r"\b(fast|quick|in a hurry| ASAP )\b", text, re.I):
        score += max(0.0, 8 - float(item.prep_time_minutes))
        reasons.append("quick to make")

    # drinks/desserts shouldn't dominate meal recommendations unless asked for
    cat_name = (item.category.name if item.category else "").lower()
    wants_drink = re.search(r"\b(drink|beverage|soda|juice|coffee|tea|shake|smoothie|beer|wine| cocktail)\b", text)
    wants_dessert = re.search(r"\b(dessert|sweet|cake|ice cream|treat)\b", text)
    is_drink = any(t in cat_name for t in ("drink", "beverage")) or \
        any(t in hay for t in ("soda", "iced tea", "lemonade", "smoothie", "shake", "coffee", "horchata", "latte", "espresso", "juice"))
    is_dessert = any(t in cat_name for t in ("dessert", "dolci", "sweet")) or \
        any(t in hay for t in ("ice cream", "cake", "tiramisu", "panna cotta", "cannoli", "cobbler", "pudding", "mochi", "churro", "cookie", "brownie"))
    if wants_drink and is_drink:
        score += 6
        reasons.append("something to drink")
    elif is_drink:
        score -= 8
    if wants_dessert and is_dessert:
        score += 6
        reasons.append("something sweet")
    elif is_dessert:
        score -= 5
    if any(t in cat_name for t in ("side", "extra", "appetizer", "antipasti")):
        score -= 2

    # generic food intent: mild popularity proxy = lower prep time
    if not reasons:
        score += max(0.0, 8 - float(item.prep_time_minutes)) * 0.2

    # small penalty for closed kitchens / unavailable handled by query filter
    return score, reasons


def recommend(message: str, limit: int = 3) -> list[dict]:
    """Score all available menu items and return ranked recommendations."""
    text = message.lower()
    tokens = set(_tokens(text))
    budget = _budget_limit(text)

    rows = db.session.execute(
        select(MenuItem, Kitchen)
        .join(Kitchen, Kitchen.id == MenuItem.kitchen_id)
        .where(MenuItem.is_available.is_(True), Kitchen.is_open.is_(True))
    ).all()

    scored = []
    for item, kitchen in rows:
        if budget is not None and float(item.price) > budget:
            continue
        score, reasons = _score_item(item, kitchen, text, tokens)
        if score <= 0:
            continue
        data = item_json(item)
        data["kitchen"] = kitchen_json(kitchen)
        data["score"] = round(score, 2)
        data["reason"] = reasons[0] if reasons else "popular pick"
        data["image_url"] = data["image_url"] or food_images.image_for(item.name)
        scored.append(data)

    scored.sort(key=lambda x: x["score"], reverse=True)
    return scored[:limit]


def respond(message: str) -> dict:
    """Entry point: returns {reply, quick_prompts, recommendations}.
    Uses the LLM (Gemini) when GEMINI_API_KEY is configured, else rules."""
    msg = (message or "").strip()
    quick = QUICK_PROMPTS if msg else []

    from . import chatbot_llm
    if msg and chatbot_llm.enabled():
        llm = chatbot_llm.respond_llm(msg)
        if llm:
            return llm

    if not msg or GREETING_RE.match(msg):
        return {"reply": GREETING, "quick_prompts": quick, "recommendations": []}
    if HELP_RE.search(msg):
        return {"reply": HELP, "quick_prompts": quick, "recommendations": []}

    recs = recommend(msg)
    lowered = msg.lower()
    food_signal = (
        FOOD_INTENT_RE.search(msg)
        or any(kw in lowered for kw in CUISINE_KEYWORDS)
        or any(kw in lowered for kw in DIETARY_KEYWORDS)
    )
    if recs:
        names = ", ".join(r["name"] for r in recs[:2])
        reply = f"Based on that, I'd go with {names}. Here are my top picks:"
    elif food_signal:
        recs = recommend("recommend something")
        reply = ("I couldn't match that exactly, but these are crowd-pleasers "
                 "right now:") if recs else FALLBACK
    else:
        return {"reply": FALLBACK, "quick_prompts": quick, "recommendations": []}

    return {"reply": reply, "quick_prompts": quick, "recommendations": recs}
