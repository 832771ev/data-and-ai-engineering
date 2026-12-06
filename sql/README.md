# SQL

De SQL-scripts voor de database `tealium_dq`.

## Mappen

- `schema/` maakt de tabellen en views aan: ruwe data, DQ-regels, resultaten en KPI's.
- `reporting/` bevat de views voor Power BI in het schema `reporting`. Zie de README in die map.
- `tests/` controleert de views en resultaten. Elke rij is een test; alle rijen moeten `ok = true` geven.

## Uitvoeren

De scripts in `schema/` en `reporting/` worden op naamvolgorde uitgevoerd bij elke
`docker compose up`. Ze kunnen veilig herhaald worden. Handmatig:

```bash
uv run python src/database/setup_database.py
```
