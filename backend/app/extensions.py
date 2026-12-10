from flask_sqlalchemy import SQLAlchemy
from flask_migrate import Migrate
import redis as redis_lib

from .config import Config

db = SQLAlchemy()
migrate = Migrate()

_redis_client = None


def get_redis():
    global _redis_client
    if _redis_client is None:
        _redis_client = redis_lib.from_url(Config.REDIS_URL, decode_responses=True)
    return _redis_client
