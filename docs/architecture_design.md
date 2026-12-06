# Architecture Design

## Overzicht

Een pipeline die elk uur Tealium-eventdata inlaadt, de datakwaliteit controleert, KPI-volumes
bewaakt op afwijkingen en de resultaten via views beschikbaar maakt voor Power BI.

De stappen in volgorde:

1. Ingestion laadt nieuwe Parquet-bestanden uit `data/raw` in PostgreSQL.
2. Daarna draaien tegelijk de completeness-check, de duplicaten-check en de KPI-volumetelling.
3. Als laatste zoekt de anomaliedetectie afwijkingen in de KPI-volumes.
4. De resultaten staan in PostgreSQL en zijn via de reporting-views beschikbaar in Power BI.

Airflow start deze stappen elk uur via de DAG `dq_monitor`.

## Componenten

### Ingestion

- `src/data_ingestion/load_tealium_files.py` laadt nieuwe Parquet-bestanden in `tealium_ingestion_raw`.
- Een bestand wordt bij opnieuw laden vervangen, nooit dubbel toegevoegd. `tealium_load_log` houdt bij wat geladen is.

### Datakwaliteit

- **Regels:** `build_dq_rules.py` zet de DQ-matrix van de business om naar `dq_event_parameter_rules`:
  per event en parameter verplicht, gewenst of n.v.t.
- **Completeness** (`check_dq_rules.py`): telt lege verplichte parameters per uur en event.
  Schrijft naar `dq_check_result`.
- **Uniciteit** (`check_duplicates.py`): telt exacte en conflicterende duplicaten per uur.
  Schrijft naar `dq_duplicate_result`.

### KPI-monitoring

- **Volume** (`kpi_volume.py`): telt unieke KPI-events per uur en combinatie.
  Schrijft naar `kpi_event_volume`.
- **Anomalieën** (`kpi_anomalies.py`): vergelijkt elk uur met hetzelfde uur op de vorige dagen
  en markeert _missing_, _drop_ of _new_. Schrijft naar `kpi_anomaly`.

### Opslag en rapportage

- **PostgreSQL** (`tealium_dq`): ruwe data en resultaattabellen in het schema `public` (`sql/schema/`).
- **Schema `reporting`**: views in een sterschema (dimensies en feiten) voor Power BI (`sql/reporting/`).
  Er wordt niets dubbel opgeslagen.

### Orkestratie

- Airflow-DAG `dq_monitor` draait elk uur. Eerst `ingest`, dan tegelijk `completeness`,
  `duplicates` en `kpi_volume`, en als laatste `kpi_anomalies`.
- Alle stappen zijn **incrementeel** via een watermark op `_ingested_at`. Geraakte uren worden
  volledig herberekend, dus een herhaalde run telt nooit dubbel.

## Ontwerpkeuzes

- **Configuratie gescheiden:** drempels in `config/pipeline_config.yaml`, wachtwoorden in `.env`,
  DQ-regels in de database (zodat SQL en Power BI ze ook kunnen gebruiken).
- **Reproduceerbaar:** Python-versie en alle pakketversies vastgelegd met uv (`uv.lock`),
  gelijk aan de Docker-image (zie `docs/project_learnings.md`).
- **Getest:** unittests in `tests/`, SQL-tests voor de views in `sql/tests/`.

## Technology Stack

- **Python 3.12**: pandas, SQLAlchemy
- **PostgreSQL 18**: opslag en reporting-views
- **Apache Airflow 3.4**: orkestratie
- **Docker Compose**: Postgres en Airflow lokaal draaien
- **uv**: reproduceerbare Python-omgeving
- **Power BI**: dashboards op schema `reporting`
