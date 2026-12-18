import os


def _env(key, default=None):
    return os.environ.get(key, default)


class Config:
    SQLALCHEMY_DATABASE_URI = _env(
        "DATABASE_URL",
        "postgresql+psycopg://ck:ck@localhost:5433/cloudkitchen",
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {
        "pool_size": int(_env("DB_POOL_SIZE", "5")),
        "max_overflow": int(_env("DB_MAX_OVERFLOW", "5")),
        "pool_timeout": int(_env("DB_POOL_TIMEOUT", "30")),
        "pool_pre_ping": True,
    }

    REDIS_URL = _env("REDIS_URL", "redis://localhost:6379/0")

    # EVENT_BUS: "redis" (local dev, Redis pub/sub) or "gcp" (Google Cloud Pub/Sub)
    EVENT_BUS = _env("EVENT_BUS", "redis")
    PUBSUB_PROJECT = _env("PUBSUB_PROJECT", "cloud-kitchen-dev")
    PUBSUB_TOPIC = _env("PUBSUB_TOPIC", "order-events")
    PUBSUB_EMULATOR_HOST = _env("PUBSUB_EMULATOR_HOST")  # e.g. localhost:8085

    # SSE: poll the DB every N seconds as a fallback alongside pub/sub wakeups
    SSE_POLL_INTERVAL_SECONDS = float(_env("SSE_POLL_INTERVAL", "2"))

    CORS_ORIGINS = [origin.strip() for origin in _env(
        "CORS_ORIGINS", "http://localhost:4200,http://localhost:4300"
    ).split(",") if origin.strip()]

    # Stub payments: never enabled in production without a real provider
    PAYMENTS_MOCK = _env("PAYMENTS_MOCK", "true").lower() == "true"
    STRIPE_SECRET_KEY = _env("STRIPE_SECRET_KEY")
    STRIPE_WEBHOOK_SECRET = _env("STRIPE_WEBHOOK_SECRET")
    STRIPE_SUCCESS_URL = _env("STRIPE_SUCCESS_URL")
    STRIPE_CANCEL_URL = _env("STRIPE_CANCEL_URL")
    STRIPE_CHECKOUT_TTL_MINUTES = int(_env("STRIPE_CHECKOUT_TTL_MINUTES", "60"))
    ENVIRONMENT = _env("APP_ENV", "development").lower()
    FORCE_HTTPS = _env("FORCE_HTTPS", "false").lower() == "true"
    TRUSTED_PROXY_COUNT = int(_env("TRUSTED_PROXY_COUNT", "0"))


class TestingConfig(Config):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = _env(
        "TEST_DATABASE_URL",
        "postgresql+psycopg://ck:ck@localhost:5433/cloudkitchen_test",
    )
