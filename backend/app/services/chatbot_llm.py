"""LLM-backed chatbot via Google Gemini (free-tier API key).

Enabled when GEMINI_API_KEY is set (backend/.env). Model overridable via
CHATBOT_MODEL (default: gemini-2.0-flash). Falls back to the rule-based
engine on any error — chatbot.respond() handles that.
"""

import json
import logging
import os
import urllib.request

from sqlalchemy import select

from ..extensions import db
from ..models import Kitchen, MenuItem
from ..api.v1.serializers import item_json, kitchen_json
from . import food_images

log = logging.getLogger("chatbot.llm")

API_URL = ("https://generativelanguage.googleapis.com/v1beta/models/"
           "{model}:generateContent?key={key}")
DEFAULT_MODEL = "gemini-2.0-flash"
TIMEOUT_S = 20


def enabled() -> bool:
    return bool(os.environ.get("GEMINI_API_KEY"))


def _catalog() -> list[dict]:
    """Compact catalog snapshot for the prompt: id, name, kitchen, price, tags."""
    rows = db.session.execute(
        select(MenuItem, Kitchen)
        .join(Kitchen, Kitchen.id == MenuItem.kitchen_id)
        .where(MenuItem.is_available.is_(True), Kitchen.is_open.is_(True))
        .order_by(Kitchen.name, MenuItem.name)
    ).all()
    return [
        {
            "id": i.id,
            "name": i.name,
            "kitchen": k.name,
            "price": str(i.price),
            "tags": i.dietary_tags or [],
            "cuisine": k.cuisine_tags or [],
            "desc": (i.description or "")[:80],
        }
        for i, k in rows
    ]


def _catalog_text(catalog: list[dict]) -> str:
    return "\n".join(
        f"#{c['id']} {c['name']} — {c['kitchen']} — ${c['price']}"
        + (f" [{', '.join(c['tags'])}]" if c['tags'] else "")
        + (f" ({c['desc']})" if c['desc'] else "")
        for c in catalog
    )


SYSTEM_PROMPT = """You are the Cloud Kitchen assistant, a friendly food-recommendation \
chatbot for a multi-restaurant cloud kitchen platform. Customers chat with you \
to get dish recommendations across all partner kitchens.

Rules:
- Recommend ONLY dishes from the provided catalog, using their #id numbers.
- Reply in warm, concise, natural language (1-3 sentences). No markdown.
- Pick 1-3 dishes that genuinely fit the user's request (cravings, diet, \
budget, speed, cuisine). If nothing fits, say so and suggest popular items.
- For greetings or non-food questions, reply helpfully and steer back to food.

Respond with JSON only, no code fences:
{"reply": "<your message>", "picks": [<item_id>, ...]}"""


def _call_gemini(message: str, catalog: list[dict]) -> dict:
    model = os.environ.get("CHATBOT_MODEL", DEFAULT_MODEL)
    key = os.environ["GEMINI_API_KEY"]
    prompt = (
        f"CATALOG (id | dish — kitchen — price | dietary tags | description):\n"
        f"{_catalog_text(catalog)}\n\n"
        f"USER: {message}"
    )
    body = {
        "system_instruction": {"parts": [{"text": SYSTEM_PROMPT}]},
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"response_mime_type": "application/json",
                             "temperature": 0.7, "maxOutputTokens": 500},
    }
    req = urllib.request.Request(
        API_URL.format(model=model, key=key),
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
        payload = json.loads(resp.read())
    text = payload["candidates"][0]["content"]["parts"][0]["text"]
    return json.loads(text)


def _rec_for(item: MenuItem, kitchen: Kitchen, reason: str = "picked for you") -> dict:
    data = item_json(item)
    data["kitchen"] = kitchen_json(kitchen)
    data["reason"] = reason
    data["image_url"] = data["image_url"] or food_images.image_for(item.name)
    return data


def respond_llm(message: str) -> dict | None:
    """Returns the same shape as chatbot.respond(), or None on failure."""
    if not enabled():
        return None
    catalog = _catalog()
    if not catalog:
        return None
    try:
        out = _call_gemini(message, catalog)
    except Exception as e:  # network, quota, parse — degrade gracefully
        log.warning("gemini call failed, falling back to rules: %s", e)
        return None

    reply = str(out.get("reply") or "").strip()
    if not reply:
        return None

    by_id = {c["id"]: c for c in catalog}
    recs = []
    for pid in (out.get("picks") or [])[:3]:
        try:
            pid = int(pid)
        except (TypeError, ValueError):
            continue
        if pid not in by_id:
            continue
        row = db.session.execute(
            select(MenuItem, Kitchen)
            .join(Kitchen, Kitchen.id == MenuItem.kitchen_id)
            .where(MenuItem.id == pid)
        ).first()
        if row:
            recs.append(_rec_for(row[0], row[1]))
    return {"reply": reply, "quick_prompts": [], "recommendations": recs,
            "provider": "gemini"}
