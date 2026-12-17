# Broncode

De Python-code van de pipeline. In Airflow draait alles via de DAG `dq_monitor`;
elk script kan ook los worden gestart.

## Mappen

- `data_ingestion/` laadt nieuwe Parquet-bestanden uit `data/raw` in de database.
- `data_validation/` controleert de datakwaliteit: lege verplichte velden en duplicaten.
- `anomaly_detection/` telt KPI-events per uur en signaleert afwijkingen.
- `database/` maakt de tabellen en views aan.
- `common/` bevat gedeelde code: instellingen, databaseverbinding, incrementele runs, logging
  (`log.py`) en de run-log (`run_log.py`, tabel `pipeline_run_log`).

## Incrementeel

De checks verwerken alleen nieuwe data. Ze bepalen welke uren geraakt zijn en tellen die uren
opnieuw. Een herhaalde run telt daardoor nooit dubbel. De werking staat beschreven in
`common/incremental.py`.
