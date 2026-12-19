FROM apache/airflow:3.4.0-python3.12

# requirements.txt is gegenereerd uit uv.lock (uv export --no-dev ...) en zet alle versies vast,
# ook de indirecte. Die versies komen overeen met de Airflow-constraints hieronder (via
# constraint-dependencies in pyproject.toml), dus lokaal (.venv) en Docker draaien dezelfde pakketten.
COPY requirements.txt /requirements.txt

RUN pip install --no-cache-dir \
    --constraint "https://raw.githubusercontent.com/apache/airflow/constraints-3.4.0/constraints-3.12.txt" \
    -r /requirements.txt
