# Project learnings

## Testdata zelf importeren

**Les:** de eerste drie lessen van de opleiding (data-ingestion).

In productie staat de Tealium-data al klaar in de bronze-laag van Azure Databricks. Voor het prototype was dat niet nodig.

**Keuze:** Toch is het inlezen van de testdata lokaal zelf gebouwd. Dat was een bewuste keuze om te leren en te oefenen met ingestion.

**Toegepast:**

- De pipeline leest Parquet-bestanden uit `data/raw` en laadt ze in een ruwe tabel.
- Een logtabel houdt bij welke bestanden al zijn ingelezen. Nieuwe bestanden worden geladen, bekende bestanden worden overgeslagen.
- Wordt een bestand opnieuw geladen, dan vervangt het de eerdere rijen van dat bestand. Zo ontstaan geen dubbele records.

**Learning:** Inlezen lijkt simpel, maar vraagt goede administratie: welke bestanden zijn al verwerkt, en wat gebeurt er als hetzelfde bestand nog eens binnenkomt? Door dit zelf te bouwen, is beter te begrijpen wat een platform als Databricks voor je regelt.

## Reproduceerbare Python-omgeving met uv

**Les:** Reproducibility & Transparency (EUR).

Een reproduceerbare omgeving betekent dat iedereen met dezelfde Python- en pakketversies werkt.

**Probleem:** De lokale omgeving en de Airflow-container gebruikten verschillende versies van Python en packages. Hierdoor kon code lokaal anders werken dan in Docker.

**Toegepast:** Overgestapt op `uv` om de Python-omgeving centraal te beheren.

- `pyproject.toml` beschrijft de benodigde packages.
- `uv.lock` legt alle exacte versies vast, inclusief indirecte afhankelijkheden.
- De Docker-image gebruikt dezelfde vastgelegde versies.

**Learning:** Leg niet alleen je directe afhankelijkheden vast, maar de volledige omgeving. Zo voorkom je verschillen tussen lokaal ontwikkelen en uitvoeren in Docker.

## Kritisch blijven op code van AI

**Probleem:** Een LLM levert vrijwel altijd code op die werkt. Werkende code is alleen niet altijd logische code. Regelmatig voegde de LLM een losse reparatie toe voor één specifieke situatie, in plaats van het onderliggende probleem op te lossen. Zo werd de code steeds ingewikkelder.

**Toegepast:** Elke voorgestelde functie is nagelopen met de vraag: lost dit het echte probleem op, of alleen dit ene geval? Losse reparaties zijn vervangen door een algemene oplossing of weggehaald.

**Learning:** Dat code draait, zegt niet dat die goed is. Wanneer je AI gebruikt, moet je elke wijziging begrijpen en durven schrappen. Anders groeit de code uit tot een verzameling uitzonderingen die niemand meer kan onderhouden.

## Frequentie van de controles

**Probleem:** In eerste instantie draaiden de controles elk uur. Dat bleek te zwaar en niet logisch. Er komt niet elk uur genoeg nieuwe data binnen om dat te rechtvaardigen, en in het weekend kijkt niemand naar de resultaten.

**Toegepast:** De controles draaien nu op werkdagen elke vier uur: om 08:00, 12:00 en 16:00. De data wordt nog steeds per uur beoordeeld. Alleen de pipeline draait minder vaak. De eerste run op maandag verwerkt het hele weekend.

**Learning:** Hoe vaak een controle draait, moet passen bij hoe snel iemand op een fout reageert. Vaker draaien dan er gekeken wordt, kost rekenkracht zonder dat het iets oplevert. De uiteindelijke frequentie moet met de business worden afgesproken.

## Van lokaal prototype naar Azure Databricks

**Probleem:** De grootste uitdaging komt nog: de overstap van een lokaal prototype naar Azure Databricks. Data engineers bij a.s.r. verwachten dat de oplossing voldoet aan de data-engineeringstandaarden van a.s.r. Het prototype is gebouwd om te leren en te bewijzen dat de aanpak werkt, niet volgens die standaarden.

**Aanpak:** Bij de overstap wordt elke functie kritisch doorgelicht. De vragen daarbij zijn: past dit bij de standaarden van a.s.r., biedt Databricks hier al een oplossing voor, en kan het simpeler?

**Learning:** Een prototype bewijst dat een idee werkt. Productie vraagt iets anders: code die past bij de bestaande standaarden en die ook door anderen te onderhouden is. Hoe eerder je die standaarden kent, hoe minder je later hoeft om te bouwen.
