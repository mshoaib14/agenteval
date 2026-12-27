# 2. Tenant isolation in the application

**Decision.** All tenants share tables. Every tenant-owned row has `organization_id`, and request handlers read through one
repository that filters on it.

**Why.** It is simple to operate and migrate, and it can be tested completely: one test calls every route with another
tenant's ids.

**Cost.** A query that goes around the repository is not caught by the database. PostgreSQL row-level security would add a
second barrier. It was left out because it needs a separate database role and a setting per transaction, including in the
worker. Add it before hosting tenants that do not trust each other's operator.
