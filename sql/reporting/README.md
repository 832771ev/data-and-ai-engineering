# Reporting (Power BI)

Power BI leest uit de views in het schema `reporting`. Die views halen hun cijfers uit de resultaattabellen in `public`.
Er wordt dus niets dubbel opgeslagen. Bij `docker compose up` worden de views vanzelf aangemaakt.

## Verbinden

Kies in Power BI Desktop **Gegevens ophalen → PostgreSQL-database** en vul dit in:

- Server: `localhost:5433`
- Database: `tealium_dq`
- Modus: **Import**

Kies daarna alleen de views uit `reporting`.

## Views

Datakwaliteit:

- `dim_hour`: één rij per uur, voor de tijdas en de filters.
- `dim_event`: één rij per event.
- `fact_completeness`: de lege verplichte waarden per uur, event en parameter.
- `fact_duplicates`: de dubbele rijen per uur.

KPI-monitoring:

- `dim_kpi_combination`: één rij per combinatie van event, business line en product.
- `fact_kpi_timeline`: het aantal KPI-events per uur en combinatie. Een uur zonder events krijgt een 0.
- `fact_kpi_events`: dezelfde aantallen, uitgesplitst naar domein en pagina.
- `fact_kpi_anomalies`: de afwijkingen. Dat is missing, drop of new.

Pipeline:

- `fact_pipeline_runs`: één rij per run van een job, met de status, de duur, de aantallen en een eventuele foutmelding.
  Deze view staat los van de rest. Er is geen relatie met `dim_hour`.

## Relaties

Alle relaties zijn één-op-veel en werken in één richting:

- `dim_hour[hour_utc]` naar `event_hour_utc` in alle fact-views.
- `dim_event[event_name]` naar `fact_completeness` en `dim_kpi_combination`.
- `dim_kpi_combination[combination_key]` naar de drie KPI-facts.

Zet `dim_hour[hour_local]` op de as van je grafieken. De sleutel zelf staat in UTC.
Dat heeft een reden. Als de wintertijd ingaat, komt 02:00 in Nederlandse tijd twee keer voor. In UTC gebeurt dat niet.

## Measures (DAX)

```DAX
Events          = SUM ( fact_duplicates[total_rows] )
Duplicate %     = DIVIDE ( SUM ( fact_duplicates[duplicate_rows] ), [Events] )
Missing %       = DIVIDE ( SUM ( fact_completeness[missing] ), SUM ( fact_completeness[expected_values] ) )
KPI events      = SUM ( fact_kpi_timeline[unique_events] )
KPI anomalies   = COUNTROWS ( fact_kpi_anomalies )
```

## Goed om te weten

- `expected_values` telt per parameter. Wil je het aantal events weten? Gebruik dan `[Events]`.
- Een lege business line of een leeg product krijgt een van twee labels:
  - `(n.v.t.)` betekent dat het event bewust niet op dat veld wordt uitgesplitst. Dat zie je aan `kpi_group_by` in `dim_kpi_combination`.
  - `(leeg)` betekent dat de waarde ontbrak in de data.
- `combination_key` is een technische sleutel. Verberg die in Power BI.
