# SQL

Hier staan de SQL-scripts voor de database `tealium_dq`.

## Mappen

- `schema/` maakt de tabellen aan. Denk aan de ruwe data, de DQ-regels, de resultaten en de KPI's.
- `reporting/` maakt de views voor Power BI aan, in het schema `reporting`. Meer uitleg vind je in de README in die map.

## Uitvoeren

Bij elke `docker compose up` draaien de scripts in `schema/` en `reporting/` vanzelf, op volgorde van hun naam.
Je kunt ze zo vaak draaien als je wilt. Er gaat niets dubbel of stuk.

Wil je ze zelf draaien? Dat doe je zo:

```bash
uv run python src/database/setup_database.py
```
