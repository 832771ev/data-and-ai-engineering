# Reporting (Power BI)

Views in het schema `reporting` voor Power BI. Ze lezen de resultaten uit `public`; er wordt
niets dubbel opgeslagen. De views worden automatisch aangemaakt bij `docker compose up`.

## Verbinden

In Power BI Desktop: **Gegevens ophalen → PostgreSQL-database**

- Server: `localhost:5433`
- Database: `tealium_dq`
- Modus: **Import**
- Kies alleen de views uit `reporting`.

## Views

Datakwaliteit:

- `dim_hour`: één rij per uur, voor de tijdas en filters.
- `dim_event`: één rij per event.
- `fact_completeness`: lege verplichte waarden per uur, event en parameter.
- `fact_duplicates`: dubbele rijen per uur.

KPI-monitoring:

- `dim_kpi_combination`: één rij per combinatie van event, business line en product.
- `fact_kpi_timeline`: aantal KPI-events per uur en combinatie (0 als er niets was).
- `fact_kpi_events`: hetzelfde, uitgesplitst naar domein en pagina.
- `fact_kpi_anomalies`: afwijkingen (missing, drop of new).

Pipeline:

- `fact_pipeline_runs`: één rij per run van een job, met status, duur, aantallen en foutmelding.
  Staat los van de andere tabellen (geen relatie met `dim_hour`).

## Relaties

Alle relaties zijn één-op-veel, in één richting:

- `dim_hour[hour_utc]` naar `event_hour_utc` in alle fact-views.
- `dim_event[event_name]` naar `fact_completeness` en `dim_kpi_combination`.
- `dim_kpi_combination[combination_key]` naar de drie KPI-facts.

Gebruik `dim_hour[hour_local]` op de as van grafieken. De sleutel is in UTC, omdat de
Nederlandse tijd bij de overgang naar wintertijd een uur dubbel heeft.

## Measures (DAX)

```DAX
Events          = SUM ( fact_duplicates[total_rows] )
Duplicate %     = DIVIDE ( SUM ( fact_duplicates[duplicate_rows] ), [Events] )
Missing %       = DIVIDE ( SUM ( fact_completeness[missing] ), SUM ( fact_completeness[expected_values] ) )
KPI events      = SUM ( fact_kpi_timeline[unique_events] )
KPI anomalies   = COUNTROWS ( fact_kpi_anomalies )
```

## Goed om te weten

- `expected_values` telt per parameter. Gebruik voor het aantal events `[Events]`.
- `(n.v.t.)` betekent dat een event bewust niet op dat veld wordt uitgesplitst (`kpi_group_by`
  in `dim_kpi_combination`); `(leeg)` betekent dat de waarde ontbrak in de data.
- `combination_key` is een technische sleutel. Verberg die in Power BI.
