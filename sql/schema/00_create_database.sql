-- Airflow keeps its own tables in this schema. docker-compose.yml points Airflow here.
-- The schema has to exist before Airflow sets up its tables. That's why setup_database.py runs first.
-- The pipeline tables live in public. The Power BI views live in reporting.
CREATE SCHEMA IF NOT EXISTS airflow;
