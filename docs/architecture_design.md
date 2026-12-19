# Architecture Design

## Overzicht

Een pipeline die op werkdagen om de 4 uur Tealium-eventdata inlaadt, de datakwaliteit controleert, KPI-volumes
bewaakt op afwijkingen en de resultaten via views beschikbaar maakt voor Power BI.

De stappen in volgorde:

1. Ingestion laadt nieuwe Parquet-bestanden uit `data/raw` in PostgreSQL.
2. Daarna draaien tegelijk de completeness-check, de duplicaten-check en de KPI-volumetelling.
3. Als laatste zoekt de anomaliedetectie afwijkingen in de KPI-volumes.
4. De resultaten staan in PostgreSQL en zijn via de reporting-views beschikbaar in Power BI.

Airflow start deze stappen op werkdagen om 08:00, 12:00 en 16:00 (Nederlandse tijd) via de DAG `dq_monitor`.

## Componenten

### Ingestion

- `src/data_ingestion/load_tealium_files.py` laadt nieuwe Parquet-bestanden in `tealium_ingestion_raw`.
- Een bestand wordt bij opnieuw laden vervangen, nooit dubbel toegevoegd. `tealium_load_log` houdt bij wat geladen is.

### Datakwaliteit

- **Regels:** `build_dq_rules.py` controleert de DQ-matrix van de business
  (`config/tealium_kpi_matrix_YYYYMMDD.csv`; bij meerdere versies die met de nieuwste datum)
  en vult in één transactie `dq_event_parameter_rules` (per event en parameter de gecontroleerde eis) en `kpi_event_setting` (de kolom `KPI group by`).
  Het draait bij elke `docker compose up` na `setup_database.py`, en met de hand na een wijziging
  in de matrix. Fouten in de matrix stoppen het script voordat de database verandert, bijvoorbeeld
  een KPI-event dat wordt opgesplitst op een veld dat voor dat event NOT APPLICABLE is.
- **Completeness** (`check_dq_rules.py`): telt lege verplichte parameters per uur en event.
  Schrijft naar `dq_check_result`.
- **Uniciteit** (`check_duplicates.py`): telt exacte en conflicterende duplicaten per uur.
  Schrijft naar `dq_duplicate_result`.

### KPI-monitoring

- **Volume** (`kpi_volume.py`): telt unieke KPI-events per uur en combinatie.
  Schrijft naar `kpi_event_volume`. Hoe een event wordt opgesplitst, staat per KPI-event in
  `kpi_event_setting` (`kpi_group_by`): `none` (één combinatie), `business_line`, of
  `business_line_product`. Na een wijziging in de matrix: `kpi_volume.py --full` om alle uren
  opnieuw te tellen.
- **Anomalieën** (`kpi_anomalies.py`): vergelijkt elk uur met hetzelfde uur op de vorige dagen
  en markeert _missing_, _drop_ of _new_. Schrijft naar `kpi_anomaly`.

### Opslag en rapportage

- **PostgreSQL** (`tealium_dq`): ruwe data en resultaattabellen in het schema `public` (`sql/schema/`).
- **Schema `reporting`**: views in een sterschema (dimensies en feiten) voor Power BI (`sql/reporting/`).

### Orkestratie

- Airflow-DAG `dq_monitor` draait op werkdagen om de 4 uur tussen 08:00 en 18:00 (cron `0 8-18/4 * * 1-5`).
  `duplicates` en `kpi_volume`, en als laatste `kpi_anomalies`.
- Alle stappen zijn **incrementeel** via een watermark op `_ingested_at`. Overlappende uren worden herberekend, dus een herhaalde run telt nooit dubbel.

### Logging en traceerbaarheid

- **Logregels**: alle modules gebruiken dezelfde logging. De logs bevatten het tijdstip, niveau, module en bericht. Airflow toont ze in de taaklogs. Lokaal bepaalt common/log.py de opmaak. We loggen onder andere het watermerk, het aantal gelezen en vervangen rijen, de gebruikte drempels, resultaten per uur en afwijkingen. Wachtwoorden en eventinhoud worden nooit gelogd.

- **Run-log** (pipeline_run_log, common/run_log.py): elke job krijgt per run één regel met de status (success, skipped of failed), start- en eindtijd, watermerk, aantallen en eventuele foutmelding. De logging gebeurt in een aparte verwerking. Daardoor blijft ook een mislukte run bewaard. De resultaten zijn zichtbaar via reporting.fact_pipeline_runs (Power BI).

- **Ongeldige bestanden**: als een bestand niet kan worden ingelezen, wordt dit als ERROR gelogd. De ingestion gaat verder met de volgende bestanden. Aan het einde faalt de taak alsnog, zodat de fout zichtbaar is in Airflow. Bij de volgende run wordt het bestand opnieuw geprobeerd.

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
