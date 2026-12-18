from flask_sqlalchemy import SQLAlchemy
from flask_migrate import Migrate
import redis as redis_lib

from .config import Config

db = SQLAlchemy()
migrate = Migrate()

_redis_clients = {}


def get_redis():
    from flask import current_app, has_app_context

    url = current_app.config.get("REDIS_URL", Config.REDIS_URL) if has_app_context() else Config.REDIS_URL
    client = _redis_clients.get(url)
    if client is None:
        client = redis_lib.from_url(url, decode_responses=True)
        _redis_clients[url] = client
    return client
