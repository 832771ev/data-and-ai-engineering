-- A separate schema for Airflow's own tables, so they stay apart from the pipeline tables.
CREATE SCHEMA IF NOT EXISTS airflow;
