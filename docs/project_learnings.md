# Project learnings

## Reproduceerbare Python-omgeving met uv

**Les:** Reproducibility & Transparency (EUR).

Een reproduceerbare omgeving betekent dat iedereen met dezelfde Python- en pakketversies werkt.

**Probleem:** De lokale omgeving en de Airflow-container gebruikten verschillende versies van Python en packages. Hierdoor kon code lokaal anders werken dan in Docker.

**Toegepast:** Overgestapt op `uv` om de Python-omgeving centraal te beheren.

- `pyproject.toml` beschrijft de benodigde packages.
- `uv.lock` legt alle exacte versies vast, inclusief indirecte afhankelijkheden.
- De Docker-image gebruikt dezelfde vastgelegde versies.

**Learning:** Leg niet alleen je directe afhankelijkheden vast, maar de volledige omgeving. Zo voorkom je verschillen tussen lokaal ontwikkelen en uitvoeren in Docker.

## Lokaal dashboard met Streamlit

**Les:** laatste opleidingsdag (Streamlit).

**Aanleiding:** Naar aanleiding van de laatste opleidingsdag is een Streamlit-app aan het project toegevoegd, om te oefenen met deze toepassing.

**Toegepast:** Een lokale webpagina (`app/`) op de views in het schema `reporting`.

- De app leest dezelfde views als Power BI. Er wordt niets dubbel berekend of opgeslagen.
- Starten met `uv run --group app streamlit run app/streamlit_app.py`, daarna openen op http://localhost:8501.

**Learning:** Door een Streamlit-app te bouwen, heb ik geleerd hoe ik een rapportagelaag uit de database kan gebruiken om datakwaliteitsresultaten op een eenvoudige en snelle manier inzichtelijk kan maken.
