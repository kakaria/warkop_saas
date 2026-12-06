# Warkop SaaS

![CI](https://github.com/kakaria/warkop_saas/actions/workflows/ci.yml/badge.svg)

Warkop SaaS is a multi-tenant REST API for coffee shops (warkop), built with Django REST Framework and PostgreSQL. Owners, managers, and cashiers use it to manage products, stock, orders, and daily reports for their own shop. It addresses problems that appear when several businesses share one database: keeping tenant data isolated, enforcing role rules, and keeping stock correct when orders arrive at the same time.

**API docs:** http://localhost:8000/api/docs/ (Swagger UI, available once the app is running). OpenAPI schema: `/api/schema/`.

## Quickstart

Requires Docker with Compose.

```bash
git clone https://github.com/kakaria/warkop_saas.git
cd warkop_saas
cp .env.example .env
docker compose up --build
```

Wait until the log shows `Listening at: http://0.0.0.0:8000`. Migrations and demo data are loaded first, which takes a few seconds. Then open http://localhost:8000/api/docs/.

Stop with `docker compose down` (add `-v` to also delete the database volume).

### Demo accounts

The demo data contains two tenants. These credentials exist only for local demo data and are not secrets.

| Tenant | `X-Tenant-Id` | Role | Email | Password |
|---|---|---|---|---|
| Warkop Senja | 1 | Owner | owner.senja@warkop-demo.test | DemoPass123 |
| Warkop Senja | 1 | Manager | manager.senja@warkop-demo.test | DemoPass123 |
| Warkop Senja | 1 | Cashier | cashier.senja@warkop-demo.test | DemoPass123 |
| Kopi Pagi | 2 | Owner | owner.pagi@warkop-demo.test | DemoPass123 |
| Kopi Pagi | 2 | Cashier | cashier.pagi@warkop-demo.test | DemoPass123 |

Tenant IDs are 1 and 2 on a fresh database.

### Trying the API in Swagger

1. Call `POST /api/v1/tenants/login/` with an account above and copy the `access` token.
2. Click **Authorize** and paste the token.
3. Set the `X-Tenant-Id` header on each request to the tenant of that account.

Using a token from Warkop Senja with `X-Tenant-Id: 2` returns `403`. A Bruno collection with the main flow (login, list products, create order, void order, reports, and this cross-tenant check) is in `docs/bruno/warkop-saas`.

## Main endpoints

All endpoints except register, login, and refresh need `Authorization: Bearer <access token>` and an `X-Tenant-Id` header. "Active member" means a user with an active membership in that tenant. Services can apply stricter role rules than the HTTP permission shown here.

| Method | Path | Who can call it | What it does |
|---|---|---|---|
| POST | `/api/v1/tenants/register/` | Public | Create a tenant and its owner account |
| POST | `/api/v1/tenants/login/` | Public | Get access and refresh tokens |
| POST | `/api/v1/tenants/refresh/` | Public | Get a new access token |
| POST | `/api/v1/tenants/invite-member/` | Owner, Manager (a Manager can only add Cashiers) | Create a staff account in the tenant |
| GET | `/api/v1/tenants/` | Owner, Manager | List members, optional `?role=` filter |
| GET, PATCH | `/api/v1/users/me/` | Active member | View or update your own name |
| GET | `/api/v1/products/` | Active member | List active products |
| POST | `/api/v1/products/create/` | Active member, role checked in service | Create a product |
| PATCH | `/api/v1/products/patch/{id}/` | Owner, Manager | Update product name or price |
| POST | `/api/v1/products/{id}/stock-adjustment/` | Owner, Manager; Cashier only for reason `SALE` | Record a stock movement |
| POST | `/api/v1/orders/create-order/` | Active member, role checked in service | Create an order and reduce stock |
| GET | `/api/v1/orders/` | Owner, Manager | List orders |
| GET | `/api/v1/orders/{id}/` | Owner, Manager | Order detail with item snapshots |
| POST | `/api/v1/orders/{id}/paid-order/` | Owner, Manager | Mark a PENDING order as PAID |
| POST | `/api/v1/orders/{id}/void-order/` | Owner, Manager | Void a PENDING order and restore stock |
| GET | `/api/v1/reports/orders/today/` | Active member | Order count for today |
| GET | `/api/v1/reports/products/today/` | Active member | Product sales for today |
| GET | `/api/v1/reports/stock-movements/today/` | Owner, Manager | Stock movements for today |

The full list, including archive and restore, is in Swagger. Not every endpoint has request and response schemas yet.

## Key technical decisions

1. **Tenant isolation.** The tenant comes from the `X-Tenant-Id` header, but the API only trusts it after finding an active `TenantMembership` for that user and tenant, and the role used for authorization comes from that membership. Tenant-aware managers return no rows when no tenant is set, and services also filter by tenant explicitly.
2. **Transactions and row locks.** Order creation and voiding run inside `transaction.atomic()` and lock the affected product rows with `select_for_update()`, in ascending ID order to avoid deadlocks. Concurrent orders for the last units of a product are serialized instead of overselling.
3. **Snapshots and audit trail.** `OrderItem` stores the product name and price at the time of sale, so later catalog changes do not alter past orders. Stock changes after a product is created are recorded as `StockMovement` rows, and corrections are new rows instead of edits.
4. **Selective DTOs.** Order creation, order voiding, and product creation use frozen dataclass DTOs, which give the service a validated input that does not depend on DRF. Simpler operations skip them.
5. **Infrastructure follows workload.** There is no Redis or Celery because no current workflow needs background processing. They can be added when a workflow, such as a large report export, needs them.

More detail, including known limitations, is in [docs/DESIGN.md](docs/DESIGN.md).

## Running the tests

The tests need a real PostgreSQL database, because the concurrency tests rely on row-level locking.

With Docker:

```bash
docker compose run --rm -e SEED_DEMO=false app python -m pytest -q
```

Without Docker, create a virtual environment, install `requirements.txt`, point `.env` at a running PostgreSQL server (`DB_HOST=localhost`), and run:

```bash
python -m pytest -q
```

GitHub Actions runs the same suite on every push to `main` and on every pull request, against a PostgreSQL service.
