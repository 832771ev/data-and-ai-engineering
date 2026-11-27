# Reporting layer (Power BI)

Views in schema `reporting`, created by [01_create_reporting_views.sql](01_create_reporting_views.sql).
They read the DQ results in `public`; nothing is stored twice.

Created automatically after `sql/schema/` by [src/setup_database.py](../../src/setup_database.py),
which runs on every `docker compose up` (service `airflow-init`), or manually:
`python src/setup_database.py`.

## Connecting

Power BI Desktop → **Get data → PostgreSQL database**
- Server: `localhost:5433`, database: `tealium_dq`
- Mode: **Import**
- Select only the four views in `reporting`.

## Model

| Table | Grain | Use |
|---|---|---|
| `dim_hour` | one row per hour | time axis and slicers (`hour_local`, `date_local`, `hour_of_day`, `weekday_name`) |
| `dim_event` | one row per event_name | filter on event / KPI event |
| `fact_completeness` | hour × event × parameter | missing values |
| `fact_duplicates` | hour | duplicate rows |

Relationships (Model view), all one-to-many, single direction:
- `dim_hour[hour_utc]` → `fact_completeness[event_hour_utc]`
- `dim_hour[hour_utc]` → `fact_duplicates[event_hour_utc]`
- `dim_event[event_name]` → `fact_completeness[event_name]`

Use `dim_hour[hour_local]` (or `date_local`) on chart axes: then both facts share one time axis.
The key is UTC because Dutch local time repeats 02:00 when summer time ends.

## Measures (DAX)

Percentages are always computed from sums, so they are correct per hour, day, week or event.

```DAX
Events             = SUM ( fact_duplicates[total_rows] )
Duplicate rows     = SUM ( fact_duplicates[duplicate_rows] )
Duplicate %        = DIVIDE ( [Duplicate rows], [Events] )

Missing values     = SUM ( fact_completeness[missing] )
Expected values    = SUM ( fact_completeness[expected_values] )
Missing %          = DIVIDE ( [Missing values], [Expected values] )

Failed checks      = SUM ( fact_completeness[failed_check] )
Critical failures  = CALCULATE ( [Failed checks], fact_completeness[severity] = "critical" )
```

Do not sum `expected_values` as a number of events: it repeats per parameter. Use `[Events]`.

## KPI module (anomaly detection)

Created by [02_create_kpi_reporting_views.sql](02_create_kpi_reporting_views.sql), from the results of
`src/anomaly_detection/kpi_volume.py` and `kpi_anomalies.py`. Only KPI events, duplicates counted once.

Per KPI event, `kpi_event_setting.group_by_business_line_product` (set in
`sql/schema/07_create_kpi_event_volume.sql`) decides whether it is split by business line + product.
Session/page level events (page_view, session_start, first_visit, engaged_session) are counted as one
whole. Labels in the facts:
- `(n.v.t.)`: not split for this event (a choice);
- `(leeg)`: split, but the value was not filled in the raw event (a data quality signal).

`combination_key` (e.g. `purchase_schade_personenauto`, `page_view_nvt_nvt`) is a technical key for
relationships: hide it in Power BI and report on `event_name`, `business_line`, `product_name`.
After changing a setting, recount with `python src/anomaly_detection/kpi_volume.py --full`.

| Table | Grain | Use |
|---|---|---|
| `dim_kpi_combination` | event_name + business_line + product_name | slicer / legend (`combination_key`) |
| `fact_kpi_timeline` | hour × combination, **0 when absent** | timelines; `anomaly_type` as marker |
| `fact_kpi_events` | hour × combination × domain × page_path | drill-down: where did it happen? |
| `fact_kpi_anomalies` | hour × combination with an anomaly | list of missing / drop / new |

Relationships (one-to-many, single direction):
- `dim_hour[hour_utc]` → `fact_kpi_timeline`, `fact_kpi_events`, `fact_kpi_anomalies` on `[event_hour_utc]`
- `dim_kpi_combination[combination_key]` → the same three facts on `[combination_key]`
- `dim_event[event_name]` → `dim_kpi_combination[event_name]`

```DAX
KPI events         = SUM ( fact_kpi_timeline[unique_events] )
KPI anomalies      = COUNTROWS ( fact_kpi_anomalies )
Missing combos     = CALCULATE ( [KPI anomalies], fact_kpi_anomalies[anomaly_type] = "missing" )
```

Timeline: line chart with `dim_hour[hour_local]` on the axis, `[KPI events]` as value and
`dim_kpi_combination[combination_key]` as legend. Drill-through to a page with `fact_kpi_events`
(`domain`, `page_path`) to see where a combination occurred.

## Notes

- "Missing values" = how many required values were empty. Events with at least one empty
  value cannot be derived from these results (they are counted per parameter).
- Both checks run on the raw data, so duplicates also count in the completeness numbers.
