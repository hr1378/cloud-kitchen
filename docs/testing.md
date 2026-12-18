# Test strategy

The project uses three test layers without any cloud dependencies:

- **Unit:** `backend/tests/test_payments_unit.py` checks exact currency-to-minor-unit conversion and rejected amounts without starting Flask, PostgreSQL, Redis, or calling Stripe.
- **Integration:** `backend/tests/test_payments_integration.py` exercises authenticated checkout, PostgreSQL order/payment/outbox transactions, Redis-backed customer carts, signed-webhook handling, duplicate delivery, and expiry/restock behavior. Stripe API calls and signature verification are stubbed; no Stripe account or network is used.
- **Browser E2E:** `frontend/e2e/restaurants.spec.mjs` uses Chromium to load the real Angular SPA, intercepts only the catalog API, filters restaurants, and navigates into a restaurant menu. This needs no backend credentials or cloud services.

## Run backend tests locally

Start local PostgreSQL and Redis from the development Compose file, then create
the test database once:

```bash
docker compose -f infra/docker-compose.yml up -d postgres redis
PGPASSWORD=ck psql -h localhost -p 5433 -U ck -d cloudkitchen \
  -c 'CREATE DATABASE cloudkitchen_test'
cd backend
TEST_DATABASE_URL=postgresql+psycopg://ck:ck@localhost:5433/cloudkitchen_test \
REDIS_URL=redis://localhost:6379/0 EVENT_BUS=redis \
  .venv/bin/python -m pytest tests/test_payments_unit.py -q
TEST_DATABASE_URL=postgresql+psycopg://ck:ck@localhost:5433/cloudkitchen_test \
REDIS_URL=redis://localhost:6379/0 EVENT_BUS=redis \
  .venv/bin/python -m pytest -m integration -q
TEST_DATABASE_URL=postgresql+psycopg://ck:ck@localhost:5433/cloudkitchen_test \
REDIS_URL=redis://localhost:6379/0 EVENT_BUS=redis \
  .venv/bin/python -m pytest -m 'not unit and not integration' -q
```

## Run browser E2E locally

```bash
cd frontend
npm ci
npm install --no-save @playwright/test@1.66.1
npx playwright install chromium
npx playwright test
```

CI provisions ephemeral PostgreSQL and Redis service containers, installs
Chromium, runs the unit and integration layers separately, then runs the
Angular unit and browser E2E suites. No Supabase project, Stripe credentials,
or external service account is used by tests.
