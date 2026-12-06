# Management summary -- Datakwaliteitsmonitoring van Tealium-eventdata

## Introductie

### Organisatiebehoefte

a.s.r. bouwt in Microsoft Azure een Marketing Data Platform (MDP) dat
online bezoekersgedrag, offline klantdata en gegevens uit Microsoft
Dynamics samenbrengt. Het platform ondersteunt onder meer
klantsegmentatie en gepersonaliseerde marketing.

Tealium registreert interacties op de websites, zoals paginaweergaven,
premieberekeningen en aankopen. Via EventStream gaan deze events met een
API-connector naar het MDP.

De kwaliteit van het MDP hangt af van de kwaliteit van deze data.
Website- en funnelreleases kunnen events laten wegvallen, verplichte
parameters verwijderen of waarden veranderen. Zulke fouten worden vaak
laat ontdekt. Rapportages missen dan conversies, segmenten raken
onvolledig en personalisatie werkt niet goed. Niet-verzonden events zijn
achteraf niet terug te halen.

Het digital marketingteam staat op niveau 1 (_Initial_) van het Data &
AI Modelling Maturity Level Model. Structurele controles ontbreken. Dit
project legt met een prototype de basis voor niveau 2
(_Defined/Repeatable_): vaste en geautomatiseerde controles. Reis en
Housley (2022) beschrijven dat datakwaliteit in de hele
data-engineeringcyclus aandacht vraagt. Dit project past dat toe op de
Tealium-datastroom.

### Doelen

Het doel is een prototype te ontwerpen, bouwen en evalueren dat
Tealium-eventdata automatisch controleert en bewaakt. De validatieregels
komen uit de bestaande KPI-eventspecificatie. Die wordt daarmee de
centrale bron voor de controles.

Het prototype onderscheidt kritieke afwijkingen van waarschuwingen en
toont de resultaten in een dashboard. Tabel 1 bevat de hoofdvraag en
deelvragen.

**Tabel 1 -- Hoofdvraag en deelvragen**

|     | Onderzoeksvraag                                                                                                                                                                             | Behandeld in                  |
| --- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------- |
| HV  | Hoe kan de kwaliteit van Tealium-eventdata in het MDP op basis van de specificatie automatisch worden gecontroleerd, zodat problemen worden ontdekt voordat ze marketingtoepassingen raken? | Conclusies                    |
| DV1 | Hoe loopt de datastroom van Tealium naar het MDP en waar ontstaan problemen?                                                                                                                | Introductie, Data-acquisitie  |
| DV2 | Welke eisen stellen toeleveranciers, ontwikkelaars en gebruikers?                                                                                                                           | Eisenpakket                   |
| DV3 | Hoe wordt de KPI-eventspecificatie een machineleesbare en onderhoudbare set regels?                                                                                                         | Data-acquisitie, Modelontwerp |
| DV4 | Waar horen de controles thuis en hoe worden ze toegepast in Azure Databricks?                                                                                                               | Systeemintegratie, Migratie   |
| DV5 | In hoeverre ontdekt en classificeert het prototype problemen correct?                                                                                                                       | Testen en evaluatie           |

Het onderzoek neemt aan dat de KPI-eventspecificatie actueel is, dat de
testdata qua structuur representatief is voor productie en dat de bewust
ingevoegde fouten de basis vormen voor de evaluatie. De scope is beperkt
tot afzonderlijke KPI-events. Relaties tussen events en inhoudelijke
controles op optionele parameters vallen buiten het onderzoek.

## Eisenpakket

### Betrokken partijen

Bij de datastroom zijn drie groepen betrokken: partijen die data
aanleveren, partijen die de oplossing bouwen en partijen die de
uitkomsten gebruiken (Tabel 2).

**Tabel 2 -- Betrokkenen en hun relatie tot de oplossing**

| Groep          | Partij of rol                  | Relatie tot de oplossing                                                                         |
| -------------- | ------------------------------ | ------------------------------------------------------------------------------------------------ |
| Toeleverancier | Web- en funnelteams            | Implementeren events op de websites, veroorzaken een groot deel van de issues en lossen deze op. |
| Toeleverancier | Beheer Tealium                 | Beheert eventdefinities en de doorlevering via EventStream.                                      |
| Toeleverancier | Eigenaar KPI-eventspecificatie | Beheert de events-paramsmatrix met de eisen per event.                                           |
| Ontwikkelaar   | Data engineers MDP             | Bouwen en beheren de gegevensinname, opslag en transformaties in Azure Databricks.               |
| Ontwikkelaar   | Data engineers MDP             | Bouwen en beheren het prototype voor validatie en monitoring.                                    |
| Gebruiker      | Marketing en analisten         | Gebruiken de data voor rapportage, segmentatie en personalisatie.                                |
| Gebruiker      | Data steward / platformbeheer  | Ontvangt signalen, onderzoekt issues en bewaakt de datakwaliteit. Dit is een beoogde rol.        |

Problemen ontstaan vaak bij de webteams, maar hebben gevolgen voor
marketing. Het prototype verbindt die twee kanten. Elk issue is terug te
leiden tot uur, event en parameter. Bij afwijkingen in KPI-volumes zijn
ook domein en pagina beschikbaar. Zo kan het juiste team gericht aan de
slag.

De Wilde et al. (2024) benadrukken dat bruikbare data-eisen input vragen
van zowel producenten als afnemers. Daarom zijn beide groepen meegenomen
in het eisenpakket.

\[Figuur 1 -- nog in te voegen: Use-case diagram (UML) van betrokkenen
en kernhandelingen\]

### Technische en organisatorische eisen

De eisen zijn verdeeld in functionele eisen (wat het systeem doet) en
niet-functionele eisen (hoe goed het dat doet). Tabel 3 toont de
prioriteit en status.

**Tabel 3 -- Eisen en status van het prototype**

| ID  | Eis                                                                                                  | Prioriteit | Status                                                    |
| --- | ---------------------------------------------------------------------------------------------------- | ---------- | --------------------------------------------------------- |
| F1  | KPI-eventspecificatie automatisch omzetten naar regels.                                              | Must       | Gerealiseerd met `build_dq_rules.py`.                     |
| F2  | Events controleren op volledigheid, geldigheid, consistentie, uniciteit en tijdigheid.               | Must       | Deels: volledigheid en uniciteit.                         |
| F3  | Verplichte afwijkingen als kritiek markeren, verwachte afwijkingen als waarschuwing; event behouden. | Must       | Ernstniveaus gerealiseerd; geen quarantaine.              |
| F4  | Issues vastleggen met event, parameter, regel, ernst en omvang.                                      | Must       | Gerealiseerd per uur × event × parameter.                 |
| F5  | Datakwaliteitsmetingen tonen in een dashboard.                                                       | Must       | Gerealiseerd met rapportageviews voor Power BI.           |
| F6  | Meldingen versturen bij overschrijding van drempels.                                                 | Should     | Nog niet gerealiseerd.                                    |
| F7  | Uitblijven van events detecteren en melden.                                                          | Must       | Nog niet gerealiseerd.                                    |
| F8  | Afwijkingen in KPI-volumes detecteren.                                                               | Could      | Gerealiseerd: missing, drop en new.                       |
| F9  | Optionele parameters inhoudelijk controleren.                                                        | Won't (nu) | Buiten scope.                                             |
| N1  | Dezelfde invoer en regels leveren dezelfde uitkomst.                                                 | Must       | Gerealiseerd met vaste controles, herhaalbare runs en uv. |
| N2  | Regels als configuratie beheren, zonder codewijziging bij nieuwe specificatie.                       | Must       | Gerealiseerd in database en `pipeline_config.yaml`.       |
| N3  | Elk issue terugleiden tot uur, regel en ernst.                                                       | Must       | Deels: specificatieversie ontbreekt.                      |
| N4  | Ontwerp overdraagbaar naar Spark in Azure Databricks.                                                | Should     | Deels: prototype gebruikt pandas.                         |
| N5  | Fouten opnieuw proberen en runs zonder dubbele resultaten herhalen; mislukte runs melden.            | Should     | Deels: herhalen is gerealiseerd, melden niet.             |
| N6  | Testdagvolume binnen afgesproken tijd verwerken en productievolume aankunnen.                        | Should     | Nog te meten; norm ontbreekt.                             |
| N7  | Dashboard en meldingen begrijpelijk voor niet-technische gebruikers.                                 | Should     | Deels: dashboard is beschikbaar, meldingen niet.          |

Beveiliging is beoordeeld met het CIA(A)-model. **Vertrouwelijkheid:**
rapportages bevatten geen visitor- of session-ID's; de database is
lokaal bereikbaar. **Integriteit:** ruwe events blijven ongewijzigd en
duplicaten worden geteld, niet verwijderd. **Beschikbaarheid:** taken
worden opnieuw geprobeerd; bewaking van ontbrekende data en mislukte
runs ontbreekt nog. **Auditability:** resultaten bewaren de toegepaste
eis en ernst. Per bestand worden laadmoment en aantal rijen vastgelegd.

Elk KPI-event en elke regel krijgt een eigenaar. Bij wijzigingen aan
websites of funnels wordt ook de specificatie gecontroleerd.

### Randvoorwaarden

De eerste randvoorwaarde is de AVG. Visitor- en session-ID's zijn
persoonsgegevens, ook als ze zijn gepseudonimiseerd. Het prototype
gebruikt daarom alleen data uit de testomgeving. De controles lezen
alleen de benodigde kolommen en de resultaattabellen bevatten
uitsluitend aggregaten.

Daarnaast gelden de volgende randvoorwaarden:

- **Platform:** a.s.r. bouwt het MDP in Azure met Azure Databricks.
  Het prototype draait lokaal voor de studie, maar de ontwerpkeuzes
  moeten overdraagbaar zijn.
- **Specificatie:** er is een actuele en versiebeheerde
  KPI-eventspecificatie nodig. De events-paramsmatrix uit het Solution
  Design van het MDP bevat 67 events, waarvan 29 KPI-events, en 134
  parameters. Daarvan zijn 53 parameters voor ten minste één KPI-event
  verplicht of verwacht.
- **Planning:** de studie loopt tot 4 januari 2027. Daarom richt het
  prototype zich op de kern van de regelcontroles en volumedetectie
  per KPI-event.

## Conceptuele data- en AI-engineeringbenadering

De aanpak staat in het Data and AI Engineering Canvas (Figuur 2). Het
prototype omvat vijf van de zes stappen uit de cursus: ingestion,
transformation, serving, model design/testing en deployment &
monitoring. Model integration valt buiten scope.

\[Figuur 2 -- nog in te voegen: Ingevuld Data and AI Engineering
Canvas\]

### Data-acquisitie en voorbereiding

In productie stuurt Tealium EventStream events via een API naar Azure
Event Hubs. Daarna gaan ze naar \[TODO: landingslocatie\] en worden ze
verwerkt in Azure Databricks (Figuur 3). De bron bepaalt wanneer en
welke data binnenkomt. Daarom zijn duidelijke afspraken met Tealium
nodig. Een API-storing is niet zichtbaar in de events zelf: die blijkt
pas als er geen data meer binnenkomt.

Het prototype verwerkt de data elk uur in batches. Dat past bij de
gewenste signalering binnen enkele uren en maakt de verwerking
eenvoudiger en reproduceerbaar. \[TODO: bevestigen of er een SLA met
Tealium bestaat.\] Een API-incident in november 2026 duurde ruim twee
dagen. Dit onderstreept het belang van bewaking op uitblijvende data.

In het prototype staan Parquet-bestanden in `data/raw`. Elk bestand
wordt in één transactie geladen in `tealium_ingestion_raw`. Bij opnieuw
laden worden bestaande rijen van dat bestand eerst verwijderd. Zo
ontstaan geen dubbele records. Per rij worden bronbestand en laadmoment
(`_ingested_at`) vastgelegd. Lege tekst en NULL gelden allebei als
ontbrekende waarde. In Azure Databricks worden events opgeslagen in een
Delta-tabel.

\[Figuur 3 -- nog in te voegen: Keten van Tealium EventStream naar Azure
Databricks en mogelijke foutlocaties\]

Een event bevat algemene velden, zoals bezoeker, sessie, consent, URL,
tijdstempels en event-ID, en eventspecifieke parameters. De
events-paramsmatrix kent vier niveaus. Het prototype controleert NON
NULLABLE en REQUIRED. IF AVAILABLE en NOT APPLICABLE vallen buiten scope
(Tabel 4). Een ontbrekende REQUIRED-parameter is kritiek bij een
KPI-event en een waarschuwing bij een overig event.

**Tabel 4 -- Niveaus in de events-paramsmatrix**

| Niveau         | Betekenis                               | Vertaling      | KPI-event    | Overig event |
| -------------- | --------------------------------------- | -------------- | ------------ | ------------ |
| NON NULLABLE   | Moet aanwezig zijn en een waarde hebben | `non_nullable` | Critical     | Critical     |
| REQUIRED       | Hoort aanwezig te zijn                  | `required`     | Critical     | Warning      |
| IF AVAILABLE   | Mag ontbreken                           | Optional       | Geen oordeel | Geen oordeel |
| NOT APPLICABLE | Hoort niet bij dit event                | n.v.t.         | Buiten scope | Buiten scope |

De ernst staat in `dq_requirement` en wordt bij elk resultaat
opgeslagen. Zo blijft zichtbaar welke ernst gold toen de controle
plaatsvond.

Tabel 5 laat zien dat een parameter per event een andere eis kan hebben.
`site_product_name` wordt bijvoorbeeld verwacht bij een
premieberekening, maar hoort niet bij een paginaweergave.

**Tabel 5 -- Uitsnede van de events-paramsmatrix**

| Parameter           | page_view      | calculation_start | purchase     |
| ------------------- | -------------- | ----------------- | ------------ |
| tealium_visitor_id  | NON NULLABLE   | NON NULLABLE      | NON NULLABLE |
| tealium_event_id    | NON NULLABLE   | NON NULLABLE      | NON NULLABLE |
| site_language       | REQUIRED       | REQUIRED          | REQUIRED     |
| site_business_line  | IF AVAILABLE   | REQUIRED          | REQUIRED     |
| site_product_name   | NOT APPLICABLE | REQUIRED          | REQUIRED     |
| site_funnel_name    | IF AVAILABLE   | REQUIRED          | IF AVAILABLE |
| ecom_transaction_id | NOT APPLICABLE | NOT APPLICABLE    | NON NULLABLE |

`build_dq_rules.py` zet de matrix om naar één regel per combinatie van
event en parameter. De regels komen in `dq_event_parameter_rules` en
zijn daardoor bruikbaar in Python, SQL en Power BI.

De testdataset komt uit Azure Databricks en bevat zeven dagen ruwe data
uit de testomgeving (13--19 november 2026): 124.956 events van 15.593
bezoekers op 21 testdomeinen. Er komen 19 van de 29 KPI-events in voor;
`purchase` ontbreekt.

Eerst is het sample vergeleken met de matrix en zijn bestaande
afwijkingen vastgelegd. Daarna zijn bewust fouten toegevoegd en gelabeld
met record, dimensie en verwacht oordeel. Ook zijn fouttypen opgenomen
die buiten de regels vallen. De dataset wordt verdeeld in een
ontwikkelset en een testset. \[TODO: verhouding vaststellen.\] Het
API-incident blijft als echte, ongelabelde testcase behouden.

### Modelontwerp en trainingsaanpak

Het project gebruikt geen machinelearningmodel, maar een regelgebaseerd
validatiemodel. De matrix bevat de gewenste uitkomsten al. Regels zijn
bovendien uitlegbaar en controleerbaar, wat belangrijk is binnen een
financiële organisatie. Historische labels om een machinelearningmodel
te trainen ontbreken. Statistiek wordt gebruikt voor afwijkingen in
volumes.

**Tabel 6 -- Controles per datakwaliteitsdimensie**

| Dimensie     | Controle                                                                 | Ernst              | Voorbeeld                                     | Status       |
| ------------ | ------------------------------------------------------------------------ | ------------------ | --------------------------------------------- | ------------ |
| Volledigheid | NON NULLABLE- en REQUIRED-parameters gevuld, per uur × event × parameter | Critical / warning | `calculation_start` zonder `site_funnel_name` | Gerealiseerd |
| Volledigheid | Eventnamen zonder regels signaleren                                      | Signaal in log     | Onbekende eventnaam                           | Gerealiseerd |
| Uniciteit    | Dubbele events onderscheiden in exact en conflicterend                   | Signaal            | Hetzelfde event tweemaal verzonden            | Gerealiseerd |
| Volume       | KPI-volume vergelijken met hetzelfde uur op voorgaande dagen             | Signaal            | `calculation_start` valt weg                  | Gerealiseerd |
| Geldigheid   | Type, formaat of toegestane waarde controleren                           | Per regel          | Verkeerd tijdstempelformaat                   | Nog niet     |
| Consistentie | Eén notatie per parameter                                                | Warning            | `nl` naast `nl-nl`                            | Nog niet     |
| Tijdigheid   | Uitblijven van data binnen tijdvenster signaleren                        | Kritiek            | Enkele uren geen events                       | Nog niet     |

Een duplicaat is **exact** als de kopieën dezelfde inhoud hebben. Een
duplicaat is **conflicterend** als de inhoud verschilt. In dat geval is
niet duidelijk welke versie juist is.

De volumedetectie in `kpi_anomalies.py` vergelijkt elk uur met hetzelfde
uur op de voorgaande zeven dagen. Een combinatie van event, business
line en product krijgt het label _missing_ als die op minimaal vier
eerdere dagen voorkwam maar nu ontbreekt. Het label _drop_ volgt als het
aantal onder de helft van de mediaan valt, bij een mediaan van minimaal 10. Het label _new_ betekent dat de combinatie niet eerder is gezien.

Deze aanpak is gekozen boven een STL-decompositie. De testdata heeft
weinig en onregelmatig verkeer. Een vergelijking met hetzelfde uur op
eerdere dagen is eenvoudiger en beter uit te leggen. Paginaweergaven en
sessie-events worden niet per product uitgesplitst. `(n.v.t.)` betekent
dat een uitsplitsing niet van toepassing is; `(leeg)` betekent dat de
waarde ontbreekt.

Het datamodel volgt in vereenvoudigde vorm het medallion-patroon (Figuur
4). `tealium_ingestion_raw` en `tealium_load_log` vormen bronze. De
resultaattabellen (`dq_check_result`, `dq_duplicate_result`,
`kpi_event_volume` en `kpi_anomaly`) en de views in `reporting` vormen
gold. Een silver-laag met gevalideerde events en quarantaine is niet
gebouwd: de controles werken op aggregaten en sluiten events niet uit.
Regels staan in `dq_requirement` en `dq_event_parameter_rules`;
instellingen en voortgang staan in `kpi_event_setting` en
`dq_watermark`.

\[Figuur 4 -- nog in te voegen: Datamodel met ruwe laag, regeltabellen,
resultaattabellen en rapportageviews\]

De drempels voor volumedetectie zijn ontwerpkeuzes: terugkijkperiode,
minimaal aantal dagen gezien, drop-ratio, minimale baseline en het
aantal uren dat opnieuw wordt beoordeeld. Ze staan in
`config/pipeline_config.yaml` en kunnen zonder codewijziging worden
aangepast. De drempels worden afgestemd op de ontwikkelset en daarna op
de testset beoordeeld.

### Systeemintegratie

Het uitgangspunt is _shift-left_: vind fouten zo vroeg mogelijk. Schema-
en verplichte-parametercontroles horen bij de gegevensinname. Controles
op verwachte parameters, geldigheid, consistentie en uniciteit horen bij
de transformatie. Tijdigheid en volume worden achteraf bewaakt, omdat ze
gegevens over een periode vergelijken.

Een storing bij de bron of in de API vraagt om een aparte controle. Als
er geen records binnenkomen, is er immers geen data om te valideren.

In het prototype draaien alle controles na de gegevensinname op de ruwe
tabel. Elke controle bewaart het laatste laadmoment (`_ingested_at`),
bepaalt welke eventuren door nieuwe data zijn geraakt en verwerkt die
uren volledig opnieuw. Daarna worden de resultaten vervangen. Het
bijwerken van resultaten en verwerkingspunt gebeurt in één transactie.
Zo ontstaan geen dubbele resultaten en wordt late data bij het juiste
uur meegenomen.

\[Figuur 5 -- nog in te voegen: Architectuur van het lokale prototype
naast de doelarchitectuur in Azure Databricks\]

In Azure Databricks sluiten de controles aan op _expectations_ in
Lakeflow Spark Declarative Pipelines. Een expectation kan een afwijking
registreren en het record behouden (_warn_), het record verwijderen
(_drop_) of de pipeline stoppen (_fail_) (Databricks, z.d.). Voor
kritieke afwijkingen ligt _drop_ of een quarantainepatroon voor de hand.
De regelconfiguratie kan worden omgezet naar expectations, zodat de
specificatie ook in productie de basis blijft.

## Implementatie van data- en AI-engineering

### Gebruikte methoden en tools

Het prototype draait lokaal. Daardoor is geen toegang tot productie
nodig, kan de beoordelaar de oplossing reproduceren en ontstaan geen
cloudkosten. Azure Databricks blijft het doelplatform. De gekozen tools
moeten daarom overdraagbaar zijn. De werkwijze met lagen, regels als
configuratie en incrementele verwerking blijft behouden.

Reis en Housley (2022) adviseren te letten op uitwisselbaarheid, kosten
en afhankelijkheid van leveranciers. Bij a.s.r. weegt de bestaande
Microsoft-investering zwaarder dan volledige onafhankelijkheid.

**Tabel 7 -- Toolkeuze en praktijkomgeving**

| Functie        | Prototype                                  | Alternatieven                     | Reden                                  | Praktijk a.s.r.                    |
| -------------- | ------------------------------------------ | --------------------------------- | -------------------------------------- | ---------------------------------- |
| Orkestratie    | Apache Airflow                             | Prefect, Dagster, cron            | Open source, lokaal in Docker          | Lakeflow Jobs / Azure Data Factory |
| Verwerking     | pandas                                     | PySpark, Polars                   | Sample past in geheugen                | PySpark                            |
| Validatie      | Eigen controles in pandas en SQL           | pandera, Great Expectations, Soda | Regels uit database, uitlegbaar        | Expectations (Lakeflow)            |
| Opslag         | PostgreSQL                                 | SQLite, DuckDB                    | Relationeel en nodig voor Airflow      | Delta / Unity Catalog              |
| Volumedetectie | Mediaan van hetzelfde uur op eerdere dagen | STL, z-score, Prophet             | Werkt bij laag testverkeer, uitlegbaar | Dezelfde logica in PySpark         |
| Rapportage     | SQL-views in sterschema                    | Losse exports                     | Geen dubbele opslag, direct bruikbaar  | Gold-views / Databricks SQL        |
| Dashboard      | Power BI Desktop                           | Streamlit, Grafana                | Past bij Microsoft-omgeving            | Power BI                           |
| Meldingen      | Nog niet gerealiseerd                      | E-mail, Teams-webhook             | —                                      | Teams en Outlook                   |
| Omgeving       | Docker Compose en uv                       | Lokale virtualenv                 | Versies vastgelegd in `uv.lock`        | Databricks-runtime                 |

De code staat op GitHub:
https://github.com/832771ev/data-and-ai-engineering.

### Gebruik van AI

AI is gebruikt als hulpmiddel bij de ontwikkeling. Het hielp bij het
aanvullen van comments en docstrings en bij het controleren en
verbeteren van code. Voorgestelde wijzigingen zijn steeds beoordeeld
voordat ze zijn overgenomen.

AI maakt geen deel uit van de pipeline. Alle datakwaliteitsoordelen
komen uit vaste, reproduceerbare regels.

### Toepassingen, testen en validatie

Het prototype heeft drie toepassingen: controles op volledigheid en
uniciteit per uur, bewaking van KPI-volumes met anomaliedetectie en
rapportage via een dashboard.

De Wilde et al. (2024) onderscheiden tests op code en tests op data.
Beide zijn toegepast. Unit tests controleren de kernlogica met kleine
datasets waarvan de uitkomst bekend is. Ze testen onder meer of NULL en
lege tekst als ontbrekend gelden, of opnieuw geladen events als exacte
duplicaten worden herkend en of een weggevallen combinatie het label
_missing_ krijgt.

SQL-tests controleren de rapportageviews. Ook vergelijken ze de
uitkomsten van Python en SQL, die duplicaten en KPI-volumes
onafhankelijk berekenen. \[TODO: integratietest van een volledige run en
reproduceerbaarheidstest toevoegen.\]

De detectiegraad wordt per ingevoegde fout en per dimensie en ernst
gemeten. Het percentage fout-positieven wordt op recordniveau bepaald.
Het afstellen van drempels en de evaluatie gebeuren op aparte datasets.
Fouttypen buiten de regels worden apart gerapporteerd en tellen niet mee
voor de norm van 90%.

**Tabel 8 -- Succescriteria en resultaten op de testset**

| Criterium                  | Meting                                                | Norm           | Resultaat |
| -------------------------- | ----------------------------------------------------- | -------------- | --------- |
| Detectiegraad              | Gevonden ingevoegde fouten, per dimensie en ernst     | ≥ 90%          | \[TODO\]  |
| Percentage fout-positieven | Correcte records die onterecht worden gemarkeerd      | ≤ 5%           | \[TODO\]  |
| Classificatie              | Issues met juiste dimensie                            | \[TODO: norm\] | \[TODO\]  |
| Aanwezigheidseisen         | NON NULLABLE en REQUIRED volgens Tabel 4              | 100%           | \[TODO\]  |
| Rapportage                 | Metingen per uur in dashboard                         | Aanwezig       | \[TODO\]  |
| Reproduceerbaarheid        | Twee runs met dezelfde invoer geven dezelfde uitkomst | Identiek       | \[TODO\]  |

De eerste controle van het oorspronkelijke sample leverde al bevindingen
op (Tabel 9). Deze zijn vastgelegd voordat fouten zijn toegevoegd.

**Tabel 9 -- Bevindingen in het oorspronkelijke testsample (13--19
november 2026)**

| Dimensie                    | Bevinding                                                                                | Omvang                |
| --------------------------- | ---------------------------------------------------------------------------------------- | --------------------- |
| Tijdigheid                  | Door een API-fout ontbreekt data van 16 november circa 17:00 tot 19 november 09:00 UTC   | Circa 64 uur          |
| Volledigheid (NON NULLABLE) | Verplichte velden ontbreken, vooral een tijdstempelveld en consentdetail                 | 0,8% van KPI-records  |
| Volledigheid (REQUIRED)     | `app_user` is overal leeg; `site_language` ontbreekt in 91% van de paginaweergaven       | 92,7% van KPI-records |
| Uniciteit                   | Records met hetzelfde event-ID, grotendeels identiek                                     | 1.174 records         |
| Geldigheid                  | Tijdstempelveld bevat ISO-datum in plaats van epoch; twee eventnamen ontbreken in matrix | Structureel           |
| Consistentie                | Taalcode wisselt tussen `nl` en `nl-nl`                                                  | Structureel           |

Deze bevindingen ondersteunen twee keuzes. Als elke ontbrekende
REQUIRED-parameter tot uitsluiting leidt, wordt 92,7% van de KPI-records
geraakt. Het onderscheid in ernst en het behouden van events zijn daarom
nodig. Daarnaast kan één structureel ontbrekend veld veel afwijkingen
opleveren. Daarom worden resultaten per uur, event en parameter
samengevoegd, niet per record. \[TODO: confusion matrix, precision en
recall per dimensie en resultaten voor fouttypen buiten de regels
toevoegen.\]

### Deployment en monitoring

Het prototype draait met Docker Compose, PostgreSQL en Airflow. Bij elke
start worden tabellen en views aangemaakt of bijgewerkt; de SQL-scripts
zijn veilig opnieuw uit te voeren.

De Airflow-DAG `dq_monitor` draait elk uur. Eerst worden bestanden
geladen. Daarna draaien de volledigheidscheck, duplicatencheck en
KPI-volumetelling gelijktijdig. De anomaliedetectie volgt als laatste.
Een mislukte taak wordt na vijf minuten één keer opnieuw geprobeerd. Er
draait maximaal één run tegelijk.

De anomaliedetectie beoordeelt de laatste 48 volledige uren opnieuw.
Late data kan daardoor een eerdere melding met het label _missing_
oplossen. Het lopende uur wordt overgeslagen.

Het dashboard gebruikt de views in `reporting`. Deze bevatten dimensies
voor uur, event en KPI-combinatie, en metingen voor volledigheid,
duplicaten, KPI-volumes en anomalieën (Figuur 6). Percentages worden uit
totalen berekend en blijven daardoor correct bij weergave per uur, dag,
week of event. De tijd wordt in UTC opgeslagen om problemen met het
dubbele uur bij de overgang naar wintertijd te voorkomen.

\[Figuur 6 -- nog in te voegen: Dashboard met datakwaliteitsmetingen\]

Meldingen zijn nog niet gebouwd. Het ontwerp kent drie niveaus: kritiek
(direct), waarschuwing (dagelijkse bundel) en informatie (dagelijkse
e-mail en dashboard). Percentages in combinatie met een minimumvolume
beperken onnodige meldingen. Per regel komt maximaal één melding per
tijdvenster en elke regel krijgt een eigenaar.

\[Figuur 7 -- nog in te voegen: Voorbeeld van een melding\]

In productie kunnen Lakeflow Jobs en Databricks SQL-alerts de meldingen
verzorgen. Kritieke meldingen gaan naar Teams; samenvattingen naar
Outlook.

### Herkomst, uitlegbaarheid en reproduceerbaarheid

Het datamodel legt de herkomst vast. Elke ruwe rij verwijst naar het
bronbestand en laadmoment. De laadhistorie registreert per bestand het
laadmoment en het aantal rijen. Resultaten bewaren uur, event,
parameter, toegepaste eis en ernst.

Ruwe events blijven ongewijzigd en kunnen met `--full` opnieuw worden
verwerkt. In productie kan Unity Catalog de herkomst van bronze via
silver naar gold vastleggen. Een versienummer van de specificatie
ontbreekt nog.

De regelgebaseerde aanpak maakt elk resultaat terug te leiden tot een
regel, event en parameter. De volumedetectie toont het werkelijke
aantal, de mediaan van eerdere dagen en het aantal dagen waarop de
combinatie voorkwam.

De oplossing is reproduceerbaar door vaste regels, herhaalbare runs en
een vastgezette omgeving. Python- en pakketversies staan in `uv.lock` en
komen overeen met de Docker-image. Code, regels en configuratie staan in
Git. Zo zijn wijzigingen te beoordelen en terug te vinden. De
regelconfiguratie beschrijft de KPI-eventspecificatie en stuurt tegelijk
de controles aan.

## Migratie naar Azure Databricks

Het prototype is lokaal gebouwd; Azure Databricks is het doelplatform.
De werkwijze blijft grotendeels gelijk, maar de techniek verandert
(Tabel 10).

**Tabel 10 -- Van prototype naar Azure Databricks**

| Onderdeel        | Prototype                                    | Azure Databricks                                       |
| ---------------- | -------------------------------------------- | ------------------------------------------------------ |
| Aanvoer          | Parquet in `data/raw`                        | Tealium EventStream → Event Hubs → streaming ingestion |
| Ruwe laag        | PostgreSQL                                   | Bronze Delta / Unity Catalog                           |
| Regels           | `dq_event_parameter_rules`, `dq_requirement` | Regeltabel omgezet naar expectations                   |
| Controles        | pandas en SQL                                | PySpark / Lakeflow expectations                        |
| Ongeldige events | Niet uitgesloten                             | Quarantaine in silver mogelijk                         |
| Incrementeel     | Watermark op `_ingested_at`                  | Streaming-checkpoints of watermark op Delta            |
| Resultaten       | Resultaattabellen en `reporting`-views       | Gold-tabellen en -views                                |
| Orkestratie      | Airflow                                      | Lakeflow Jobs                                          |
| Configuratie     | `pipeline_config.yaml`                       | Pipeline- of jobparameters                             |
| Geheimen         | `.env`                                       | Azure Key Vault                                        |
| Omgeving         | Docker Compose en uv                         | Databricks-runtime                                     |
| Meldingen        | Nog niet gerealiseerd                        | Lakeflow Jobs en SQL-alerts naar Teams en Outlook      |

Bij de migratie verdienen zes punten aandacht:

- **Tijd:** laadmoment (`_ingested_at`) bepaalt welke data nieuw is;
  eventtijd bepaalt welk uur opnieuw wordt gecontroleerd.
- **Controles per record:** expectations kunnen events behouden,
  verwijderen of apart zetten. Bepaal eerst welke afwijkingen een
  event echt ongeldig maken. Te strenge regels kunnen veel events
  afkeuren.
- **Kosten en schaal:** na een storing kan een run veel uren tegelijk
  verwerken. Verwerking in kleinere delen en partitionering of
  clustering kunnen pieken beperken.
- **Verwerking:** pandas moet bij productievolumes worden vervangen
  door Spark of SQL. De logica blijft gelijk: bepaal geraakte uren,
  tel ze opnieuw en vervang de resultaten.
- **Rapportage:** de `reporting`-views kunnen gold-views worden. Het
  Power BI-model en de DAX-metingen kunnen behouden blijven.
- **Testen:** unit tests blijven bruikbaar; SQL-tests moeten worden
  aangepast voor Databricks SQL.

## Evaluatie

### Verwachte voordelen en risico's

De resultaten moeten kritisch worden beoordeeld. De testomgeving heeft
minder verkeer en ander gedrag dan productie. De ingevoegde fouten zijn
vooraf bekend, waardoor de scores binnen de controles hoger kunnen
uitvallen dan in de praktijk. Fouttypen buiten de regels tonen wat de
aanpak mist: waarden die technisch geldig zijn, maar inhoudelijk niet
kloppen.

De controles zijn afhankelijk van de specificatie. Een verouderde
specificatie leidt tot onterechte meldingen of gemiste problemen. De
testdata bevat weinig volumeafwijkingen en `purchase` ontbreekt.
Daardoor kan de belangrijkste conversie niet met echte data worden
getest.

De eerste verkenning laat zien dat matrix en praktijk niet altijd
overeenkomen. `app_user` is in alle records leeg. Dit kan wijzen op een
verouderde eis of een structurele tagfout. De eigenaar van de
specificatie moet dit onderzoeken voordat de regel wordt aangepast.

Het prototype kan problemen kort na een release signaleren en zo herstel
versnellen en dataverlies beperken. Het API-incident laat zien waarom
controle op uitblijvende data prioriteit heeft. Die controle is nog niet
gebouwd. Daarnaast kan de aanpak het vertrouwen in KPI's vergroten en
dienen als basis voor uitbreiding naar andere MDP-bronnen.

**Tabel 12 -- Risico's en maatregelen**

| Risico                         | Gevolg                          | Maatregel                                                     |
| ------------------------------ | ------------------------------- | ------------------------------------------------------------- |
| Uitblijvende data niet ontdekt | Storing blijft onopgemerkt      | Controle op uitblijvende data bouwen                          |
| Te veel meldingen              | Meldingen worden genegeerd      | Percentages, minimumvolume, samenvoegen en eigenaar per regel |
| Verouderde specificatie        | Onterechte of gemiste issues    | Specificatie koppelen aan releases en versiebeheer            |
| Fouten buiten regels           | Onterechte zekerheid            | Volumedetectie en periodieke regelreview                      |
| Privacy                        | Persoonsgegevens in rapportages | Alleen aggregaten opslaan en benodigde kolommen lezen         |
| Kennis bij één persoon         | Kwetsbaar beheer                | Documentatie en overdracht aan platformteam                   |

### Onderhoud, privacy en beveiliging

Elk KPI-event en elke regel krijgt een eigenaar. Wijzigingen aan
websites of funnels moeten leiden tot een controle van de specificatie.
Nieuwe specificaties kunnen zonder codewijziging worden ingelezen.
Onbekende eventnamen worden bij elke run gemeld.

Elke controle leest alleen de benodigde kolommen. Resultaattabellen en
rapportageviews bevatten alleen aggregaten, zonder visitor- of
session-ID's.

Wachtwoorden staan niet in Git, maar in een lokaal `.env`-bestand. In
productie hoort dit beheer in Azure Key Vault. De database is lokaal
alleen vanaf de eigen machine bereikbaar. In productie wordt toegang per
rol geregeld via Unity Catalog en worden runs en resultaten vastgelegd.

### Bewaartermijnen

Het prototype verwijdert nog geen data. Ruwe events en resultaten
blijven onbeperkt bewaard. Voor productie moet a.s.r. bewaartermijnen
vaststellen. De AVG schrijft voor dat persoonsgegevens niet langer
worden bewaard dan nodig. Juridische Zaken en de privacy officer moeten
de termijnen bepalen. \[TODO: bewaartermijnen opvragen bij Juridische
Zaken.\]

Bij die keuze zijn zes punten van belang:

- **Soort data:** ruwe events bevatten visitor- en session-ID's;
  resultaten bevatten alleen aggregaten. Mogelijk gelden verschillende
  termijnen.
- **Doel:** ruwe data is tijdelijk nodig voor herberekening en
  onderzoek. Aggregaten kunnen langer bruikbaar blijven voor trends.
- **Volumedetectie:** de controle kijkt zeven dagen terug en
  beoordeelt de laatste 48 uur opnieuw.
- **Delta:** oude tabelversies blijven bestaan tot ze worden
  opgeruimd. Dit moet binnen de bewaartermijn passen.
- **Rechten en consent:** verwijderverzoeken en ingetrokken consent
  moeten ook in ruwe en eventuele quarantaindata worden verwerkt.
- **Testdata:** ook voor testdata en exports moet een bewaartermijn
  gelden.

Juridische Zaken moet bepalen welke termijn geldt voor ruwe eventdata
met gepseudonimiseerde ID's, of aggregaten langer mogen blijven, welke
termijn voor quarantaine geldt en hoe verwijdering wordt aangetoond.

## Toekomstmogelijkheden

Deze onderwerpen vragen aandacht in een volgende fase.

### Gevoelige data

Parameters kunnen onbedoeld persoonsgegevens bevatten, bijvoorbeeld in
URL's of vrije tekst. Bepaal hoe dit wordt ontdekt en wat er met zulke
events gebeurt. Rapportages mogen geen gevoelige URL-parameters tonen.

### Schaalbaarheid en vertraging

Het productievolume is groter dan het testvolume. Bepaal wanneer
verwerking per uur niet meer voldoet, welke vertraging acceptabel is en
wie de kosten van verwerkingspieken bewaakt. Het verschil tussen
eventtijd (`tealium_timestamp_utc`) en laadmoment (`_ingested_at`) kan
de vertraging zichtbaar maken. Houd rekening met weinig verkeer,
stilstaande connectoren en klokverschillen.

### Connectoren en Event Hubs

Een stilstaande connector kan de pipeline zonder data laten draaien.
Event Hubs bewaart berichten maar beperkt; langdurige uitval kan daarom
tot dataverlies leiden. Leg per schakel vast wie verantwoordelijk is en
welke beschikbaarheidsafspraken gelden. Onderzoek ook hoe dubbele events
na herstel worden afgehandeld.

### Meldingen

Wijs per regel een eigenaar aan. Voorkom herhaalde meldingen over
hetzelfde probleem en bepaal wat buiten kantooruren gebeurt. Meldingen
moeten genoeg informatie bevatten om actie te ondernemen, maar mogen
geen persoonsgegevens bevatten.

### Klantrelatie-ID's

Klantrelatie-ID's maken koppeling aan bekende klanten mogelijk en
verhogen het privacyrisico. Hashen is pseudonimiseren, niet
anonimiseren. Bepaal wie koppelingen mag maken, wie het oorspronkelijke
ID mag zien en hoe sleutels worden beheerd. Onderzoek of een DPIA nodig
is en hoe consent en doelbinding gelden. Voor datakwaliteitscontrole is
meestal alleen nodig om te weten of een ID gevuld en geldig is; verwerk
het ID zelf niet als dat niet nodig is.

## Conclusies en aanbevelingen

De hoofdvraag was hoe a.s.r. de kwaliteit van Tealium-eventdata
automatisch kan controleren op basis van de KPI-eventspecificatie. Het
prototype laat zien dat dit kan met een regelgebaseerd framework. Het
zet de specificatie om naar regels, controleert elk uur op volledigheid
en uniciteit, signaleert afwijkingen in KPI-volumes en toont de
resultaten in Power BI. Kritieke afwijkingen en waarschuwingen worden
apart vastgelegd.

De datastroom loopt van Tealium EventStream via Event Hubs naar Azure
Databricks. Problemen ontstaan vooral bij de tagging op websites, maar
ook in de API (DV1). Toeleveranciers en gebruikers hebben behoefte aan
tijdige, uitlegbare signalen met duidelijk eigenaarschap (DV2). De
events-paramsmatrix kan worden omgezet naar regels in de database. NON
NULLABLE en REQUIRED worden gecontroleerd; de ernst hangt af van het
type event. IF AVAILABLE en NOT APPLICABLE vallen buiten scope (DV3).

Verplichte parameters horen bij de gegevensinname. Andere controles op
afzonderlijke records horen bij de transformatie. Uitblijvende data,
tijdigheid en volume vragen om bewaking achteraf. Deze indeling sluit
aan op Azure Databricks (DV4).

De eerste controle van het testsample vond onder meer een API-storing
van circa 64 uur, dubbel verzonden events en structureel ontbrekende
parameters. De detectiegraad, het percentage fout-positieven en de
classificatie moeten nog op de testset worden vastgesteld (DV5).

Het prototype realiseert de kern, maar is nog niet compleet. Controles
op geldigheid, consistentie en tijdigheid ontbreken. Ook het ontdekken
van uitblijvende data en het versturen van meldingen moeten nog worden
gebouwd. Vooral de controle op uitblijvende data heeft prioriteit: een
stille storing kan grote gevolgen hebben terwijl de pipeline blijft
draaien.

De aanbeveling is om het framework over te zetten naar Azure Databricks
met Lakeflow Spark Declarative Pipelines, expectations en een
quarantainemogelijkheid in Unity Catalog. Meldingen kunnen via Teams
worden verstuurd. Voor de overstap zijn eerst afspraken nodig over
bewaartermijnen en het gebruik van klantrelatie-ID's.

Daarna kan a.s.r. de controle op optionele parameters uitbreiden, de
specificatie als data contract met de webteams vastleggen en het
framework uitbreiden naar Microsoft Dynamics en offline klantdata. Zo
kan het digital marketingteam doorgroeien van volwassenheidsniveau 1
naar niveau 2.

## Literatuurlijst

Batini, C., Cappiello, C., Francalanci, C., & Maurino, A. (2009).
Methodologies for data quality assessment and improvement. _ACM
Computing Surveys, 41_(3), Artikel 16.

Databricks. (z.d.). _Manage data quality with pipeline expectations_.
Microsoft Learn. Geraadpleegd op \[TODO: datum\], van
https://learn.microsoft.com/azure/databricks/ldp/expectations

De Wilde, D., Kassapian, F., Gligorevic, J., Perafan, J. M., Benninga,
L., Granados Lopez, R. A., & Laurindo Pereira, T. (2024). _Fundamentals
of analytics engineering: An introduction to building end-to-end
analytics solutions_. Packt Publishing.

Reis, J., & Housley, M. (2022). _Fundamentals of data engineering: Plan
and build robust data systems_. O'Reilly Media.

## Bijlage A -- Traceability naar de beoordelingscriteria

| Beoordelingscriterium                                        | Aangetoond in                                                                  |
| ------------------------------------------------------------ | ------------------------------------------------------------------------------ |
| 1. Technisch-organisatorisch vraagstuk analyseren            | Organisatiebehoefte; Data-acquisitie en voorbereiding                          |
| 2. Onderzoeksvragen en aannames formuleren                   | Doelen                                                                         |
| 3. Technische, infrastructurele en organisatorische eisen    | Eisenpakket                                                                    |
| 4. Benodigde tools en methoden vaststellen                   | Gebruikte methoden en tools; Systeemintegratie; Migratie naar Azure Databricks |
| 5. Kwantitatieve modellen en data-/AI-workflow uitvoeren     | Modelontwerp en trainingsaanpak; Implementatie                                 |
| 6. Kwaliteit en betekenis van resultaten kritisch beoordelen | Toepassingen, testen en validatie; Verwachte voordelen en risico's             |
| 7. Randvoorwaarden, waarde en risico's aangeven              | Randvoorwaarden; Evaluatie; Bewaartermijnen; Toekomstmogelijkheden             |
| 8. Correct en bondig rapporteren, GitHub-code delen          | Gehele rapport; link bij Gebruikte methoden en tools                           |
