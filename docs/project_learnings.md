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
