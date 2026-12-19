# Broncode

Hier staat de Python-code van de pipeline. In Airflow start de DAG `dq_monitor` alle stappen.
Je kunt elk script ook los starten.

## Mappen

- `data_ingestion/` laadt de nieuwe Parquet-bestanden uit `data/raw` in de database.
- `data_validation/` laadt de regels uit de KPI-matrix en controleert de datakwaliteit. Het zoekt naar lege verplichte velden en naar duplicaten.
- `anomaly_detection/` telt de KPI-events per uur en meldt afwijkingen.
- `database/` maakt de tabellen en views aan.
- `common/` bevat de code die alle scripts delen. Denk aan de instellingen, de databaseverbinding en de incrementele runs.
  Ook de logging (`log.py`) en de run-historie (`run_log.py`, tabel `pipeline_run_log`) staan hier.

## Incrementeel

De checks kijken alleen naar nieuwe data. Ze zoeken uit welke uren nieuwe data hebben en tellen die uren helemaal opnieuw.
Draai je een check twee keer, dan telt er dus niets dubbel. Hoe dat precies werkt, lees je in `common/incremental.py`.
