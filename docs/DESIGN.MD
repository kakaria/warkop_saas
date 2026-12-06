# Design Notes

Warkop SaaS is a multi-tenant backend for coffee shops. The scope is small on purpose: each core workflow has explicit rules for tenant isolation, authorization, transactions, concurrency, and historical data. This document explains how those parts work and why they were built this way.

## Architecture

The code is layered so that HTTP concerns stay separate from business logic and data access.

```
HTTP Request
    ↓
View
    ↓
Serializer
    ↓
DTO (when meaningful)
    ↓
Service / Use Case
    ↓
ORM / PostgreSQL
    ↓
Response Serializer
    ↓
HTTP Response
```

- **Views** handle the HTTP request and response.
- **Serializers** define the HTTP input and output contract.
- **DTOs** give the service an explicit input contract for more complex use cases.
- **Services** enforce business rules, authorization, tenant isolation, transactions, and concurrency control.

Simple operations use DRF generic views directly. Complex workflows use plain `APIView` classes and services, which keeps views thin. A consequence is that OpenAPI schemas cannot be inferred for `APIView` classes, so they are added with `@extend_schema`.

## Multi-tenancy and security

Several businesses share one database and one application, and their data is kept apart.

**Selecting the tenant.** The client sends the tenant ID in the `X-Tenant-Id` header. A middleware stores it in a thread-local variable for the duration of the request and clears it afterwards. The permission class `IsAuthenticatedAndHasTenant` then checks the database for an active membership (`left_at` is empty) for that user and tenant, and rejects the request if there is none. Services receive the resolved `TenantMembership` as the actor and use its tenant and role. Role and tenant claims inside the JWT are not used to authorize requests.

**Data access.** Tenant-aware managers filter queries by the current tenant and return an empty queryset when no tenant is set, so a missing tenant context returns no data instead of all data. Critical service queries also filter by `tenant_id` explicitly, as a second layer.

**Two authorization boundaries.** DRF permissions protect the HTTP entry point. Services check roles independently, so the rules still apply if a service is called outside an HTTP request, for example from the seed command.

**Default deny.** DRF's default permission is `IsAuthenticated`, so a view that forgets `permission_classes` is closed. A test lists every API view and fails if one is public unintentionally or checks login without checking tenant membership.

**Client input is intent, not authority.** The server decides the actor, the tenant scope, the current state of the resource, and the resulting state.

## Authentication

Login uses JWT (`djangorestframework-simplejwt`). Access tokens last 12 hours and refresh tokens 7 days. Refresh rotation is enabled, but token blacklisting is not, so an old refresh token stays valid until it expires. Tenant-scoped endpoints check membership in the database on every request, so a user who left a tenant is rejected there even if their token is still valid.

## Transactions and concurrency

Some workflows change several rows that must stay consistent. Creating an order changes:

```
Order
+ OrderItem
+ Product.stock
+ StockMovement
```

All of these run in one `transaction.atomic()` block, so a failure cannot leave partial state.

Decisions that depend on mutable data also use row-level locking. Order creation locks the requested product rows with `select_for_update()`, checks stock for every item, and only then writes. If two orders compete for the last units of a product, one transaction takes the lock first and the second evaluates stock against the updated value after the first commits. Product IDs are always locked in ascending order, which prevents deadlocks caused by two transactions locking the same rows in different orders. Voiding an order locks its products the same way.

`transaction.atomic()` provides atomicity, and `select_for_update()` provides concurrency control. They are used where the workflow needs them, not by default for every service.

## Historical data and audit trail

Current state and historical truth are stored separately. `Product` holds the current catalog and stock. `OrderItem` stores the product name and price at the time of the sale, so changing a product later does not change what an old order meant.

Stock changes are recorded as `StockMovement` rows with direction, quantity, reason, actor, and timestamp. Archiving a product removes it from the catalog but leaves the orders and movements that reference it intact. When something must be corrected, a new movement is added instead of editing the old one.

## Business rules and state

Order changes are explicit state transitions (`PENDING` to `PAID` or `VOID`), not generic updates. Voiding is its own command: it checks that the order is still `PENDING`, requires an Owner or Manager, and restores stock through new `ADD` movements. A Cashier cannot void. These rules live in the service layer, so they apply however the workflow is invoked.

## Testing

The suite uses pytest and pytest-django and focuses on business behavior and security rules:

- tenant isolation and cross-tenant access
- role-based authorization and membership lifecycle
- product and inventory rules
- order creation, payment, and void transitions
- rollback across multi-model changes
- concurrency on stock changes and order state
- timezone-aware reports and business-day boundaries
- order snapshots and stock audit behavior
- view permissions for every API endpoint, and that profile updates ignore privileged fields

Concurrency tests use thread barriers and explicit database connection handling, and run against PostgreSQL, because they depend on row-level locking. Failure-path tests check the persisted state after an exception to confirm that rejected operations leave nothing behind.

## DTOs and infrastructure

DTOs are used for order creation, order voiding, and product creation. They keep services independent of DRF and make the expected input explicit. Simpler operations skip them because the extra layer would add no clarity.

Redis and Celery are not part of the project because no current workflow needs background processing. This keeps the system smaller. If a requirement such as a large report export appears, asynchronous processing can be added then.

## Known limitations

- The initial stock of a new product is not recorded as a `StockMovement`. The audit trail starts with the first change after creation.
- Services only insert stock movements, but nothing at the database level prevents updates or deletes.
- Product name uniqueness is checked case-insensitively in the application. The database constraint is case-sensitive, so two concurrent requests could create names that differ only by letter case.
- Refresh tokens are not revoked after rotation or logout, and there is no logout endpoint.
- The tenant context uses `threading.local`, which fits synchronous WSGI workers. An async (ASGI) setup would need `contextvars`.
- Migrations run when the container starts, which assumes one app instance.
- `/health/` reports that the process is running and does not check the database.
- Not every endpoint has request and response schemas in the OpenAPI document yet.

## Scope

The project covers tenants and memberships, products and inventory, orders and their lifecycle, stock movements and audit history, and timezone-aware daily reports. It does not include payment gateway integration, asynchronous infrastructure, distributed services, or real-time communication.
