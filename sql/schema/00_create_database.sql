-- Schema for Airflow's own metadata tables (search_path in docker-compose.yml).
-- Must exist before `airflow db migrate`; our tables are in public, Power BI views in reporting.
CREATE SCHEMA IF NOT EXISTS airflow;
