# KPI-matrix

In deze map hoort de Tealium KPI event-matrix. Daarin legt de business per event vast welke parameters gevuld moeten zijn.
De pipeline maakt er de regels van voor de datakwaliteitschecks.

De matrix zelf staat niet in git. Je moet hem dus zelf in deze map zetten.

## Naam van het bestand

Het bestand heet `tealium_kpi_matrix_JJJJMMDD.csv`, met de datum van de versie. Bijvoorbeeld:

```text
tealium_kpi_matrix_20261126.csv
```

Staan er meerdere versies in de map? Dan kiest het script de nieuwste, dus die met de laatste datum.
