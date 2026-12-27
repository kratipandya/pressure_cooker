# Database

SQLite, stored in `data/db/pressure_cooker.db` (private, never committed).

| Table | One row per | Notes |
|---|---|---|
| `daily_log` | day | Totals as recorded, plus notes |
| `meal_log` | meal or snack | Several per day are fine |
| `weight_entry` | day | Weight in kg |

- An empty value means "not recorded". It is not zero.
- Daily totals are stored, not calculated, because recorded totals don't always equal the sum of the meals.

## Changing a table

1. Edit `src/pressure_cooker/db/models.py`.
2. Create a migration: `uv run alembic revision --autogenerate -m "add x to y"`
3. Read the new file in `db/migrations/versions/`. Autogenerate can get renames wrong.
4. Apply it: `make migrate` (`make start` also does this).
