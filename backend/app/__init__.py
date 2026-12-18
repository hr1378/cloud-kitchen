from dotenv import load_dotenv

load_dotenv()

from flask import Flask
from flask_cors import CORS
from flask_migrate import Migrate

from .config import Config
from .extensions import db, migrate, get_redis
from .middleware import rate_limit_login, register_middleware
from .models import *  # noqa: F401,F403 — register models for migrations


def create_app(config_object=Config):
    app = Flask(__name__)
    app.config.from_object(config_object)
    if not app.config.get("TESTING") and app.config.get("ENVIRONMENT") == "production":
        if app.config.get("PAYMENTS_MOCK", True):
            raise RuntimeError("PAYMENTS_MOCK must be false in production")
        if not app.config.get("FORCE_HTTPS", False):
            raise RuntimeError("FORCE_HTTPS must be enabled in production")
        origins = app.config.get("CORS_ORIGINS", [])
        if not origins or any("localhost" in origin for origin in origins):
            raise RuntimeError("CORS_ORIGINS must contain production origins only")
    app.config.setdefault("TAX_RATE", "0.08")
    app.config.setdefault("MAX_CONTENT_LENGTH", 8 * 1024 * 1024)

    db.init_app(app)
    migrate.init_app(app, db)
    CORS(app, origins=app.config["CORS_ORIGINS"])
    register_middleware(app)

    from .api.v1 import api_v1_bp
    app.register_blueprint(api_v1_bp, url_prefix="/api/v1")

    # Rate-limit credential endpoints
    from .api.v1 import auth as auth_api
    app.view_functions["api_v1.auth.login"] = rate_limit_login(
        app.view_functions["api_v1.auth.login"]
    )

    @app.get("/health")
    def health():
        return {"status": "ok"}

    return app
