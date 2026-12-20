# Database migrations

The Alembic migration chain is initialized. The first revision is intentionally
a no-op baseline: business tables will be introduced only after the domain/data
architecture is reviewed and approved.

Run from the repository root:

```sh
sh scripts/db-migrate.sh
```

Create a new revision after changing approved SQLAlchemy models:

```sh
sh scripts/db-revision.sh "describe approved schema change"
```

Do not put production credentials or real member data in migration files.
