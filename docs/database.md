# Database

SQLite, stored in `data/db/pressure_cooker.db` (private, never committed).

| Table | One row per | Notes |
|---|---|---|
| `daily_log` | day | Recorded totals, notes, and whether the day is closed |
| `meal_log` | meal or snack | Several per day are fine |
| `weight_entry` | day | Weight in kg |
| `food_item` | food | Saved from Open Food Facts or USDA, per 100 g |
| `food_search` | online search | Which foods a search found, so it isn't repeated |

- An empty value means "not recorded". It is not zero.
- **Recorded totals:** a day with its own totals (every imported day) keeps them, because they don't always equal the sum of the meals. Changing a meal moves the total by the same amount.
- **All other days:** the totals are the sum of the meals, worked out when read.
- `source_file` is empty for anything added or edited in the app. `make import` never changes a day that has such a row.

## Changing a table

1. Edit `src/pressure_cooker/db/models.py`.
2. Create a migration: `uv run alembic revision --autogenerate -m "add x to y"`
3. Read the new file in `db/migrations/versions/`. Autogenerate can get renames wrong.
4. Apply it: `make migrate` (`make start` also does this).
