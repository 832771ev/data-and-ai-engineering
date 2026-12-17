# Data and AI Engineering - Final Project Template

## Course Overview

This repository serves as a template for your 12-week Data and AI Engineering final project. You will build a complete data pipeline within your own business context, demonstrating end-to-end data engineering and AI capabilities.

## Project Structure

```
data-and-ai-engineering/
├── README.md                 # This file - project overview
├── pyproject.toml            # Dependencies (uv), zie docs/project_learnings.md
├── uv.lock                   # Exacte versies van alle pakketten (gegenereerd door uv)
├── .python-version           # Python-versie (3.12, gelijk aan Docker)
├── requirements.txt          # Gegenereerd uit uv.lock voor de Docker-image
├── app/                      # Streamlit-dashboard op de reporting-views
├── config/                   # Configuration files
├── data/                     # Data storage and management
├── src/                      # Source code modules
├── sql/                      # Database scripts and queries
├── docs/                     # Project documentation
├── tests/                    # Testing suite
└── deployment/               # Infrastructure and deployment
```

## Dashboard (Streamlit)

Een lokale webpagina op dezelfde views als Power BI (schema `reporting`). Postgres moet draaien
(`docker compose up -d` in `deployment/`) en `.env` moet naar `localhost:5433` wijzen.

```bash
uv run --group app streamlit run app/streamlit_app.py
```

Open daarna http://localhost:8501. Pagina's: **Overzicht** (kerncijfers en trend per uur),
**Datakwaliteit** (lege verplichte waarden en dubbele rijen), **KPI-monitoring** (verloop per
combinatie, afwijkingen en een drill-down naar pagina's) en **Pipeline-runs** (elke run van elke
job, met status en foutmelding). Streamlit zit in de dependency group
`app`, dus niet in `requirements.txt` of de Docker-image.

## Getting Started

This template repository contains example e-commerce data and code to demonstrate the recommended project structure. **Replace the example content with your own project while using this folder structure as a starting point.** Deviations to the structure are allowed, depending on your project needs.

### Step 1: Setup
1. Clone this template and create your own repository
2. Review the folder structure and example files to understand the layout

### Step 2: Planning
3. Choose your business domain and data problem
4. Complete the project proposal in `docs/project-proposal.md`
5. Get instructor approval before proceeding

### Step 3: Implementation
6. Replace sample data in `data/raw/` with your own datasets
7. Rewrite the Python modules in `src/` for your specific use case
8. Update configuration files in `config/` for your data sources
9. Modify `requirements.txt` to include only the libraries you need

### Step 4: Final Deliverable
10. Remove all template content, instructions, and example code
11. Ensure your repository contains only your project implementation


## Project Requirements

Your final project must include:

**Required Components:**
- **At least 3 data engineering pipeline steps** from the list below
- **Executive Report**: Management-focused summary (max 3000 words)
- **Technical Documentation**: Clear documentation of your implementation
- **At least 1 Test**: Unit test or integration test for your code

**Data Engineering Pipeline Steps (choose at least 3):**
1. **Data Ingestion**: Extract data from various sources
2. **Data Processing**: Clean, transform, and validate data
3. **Data Storage**: Design and implement appropriate storage solutions
4. **Data Pipeline**: Automated, scheduled data workflows
5. **Analytics/ML**: Generate insights or build predictive models
6. **Monitoring**: Track pipeline performance and data quality

## Evaluation Criteria

- **Technical Implementation** (40%): Model quality, code quality, architecture, and best practices
- **Business Value** (25%): Relevance and impact of your solution
- **Data and AI Engineering** (20%): Pipeline design, security, scalability, and reliability
- **Documentation** (15%): Clear documentation and presentations

## Support

- Use weekly check-ins to track progress
- Submit your project proposal for approval

## License

This template is provided for educational purposes.
