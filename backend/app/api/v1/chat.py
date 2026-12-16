"""Chatbot endpoint: menu recommendations + greetings."""

from flask import Blueprint, jsonify, request

from ...services import chatbot

bp = Blueprint("chat", __name__, url_prefix="/chat")


@bp.post("/message")
def message():
    body = request.get_json(silent=True) or {}
    text = (body.get("message") or "")[:500]
    return jsonify(chatbot.respond(text))


@bp.get("/greeting")
def greeting():
    return jsonify(chatbot.respond("hi"))
