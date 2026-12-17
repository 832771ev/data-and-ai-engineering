-- Schema for Airflow's own tables (search_path in docker-compose.yml); must exist before
-- `airflow db migrate`. Pipeline tables are in public, Power BI views in reporting.
CREATE SCHEMA IF NOT EXISTS airflow;
