# Körning 1: 2026-12-03

50 svenska köpfrågor × 3 körningar = 150 AI-svar, OpenAI med webbsök (plats Sverige),
10 butiker. Rapport: `reports/rapport-sportgymbutiken.html`. Data: `data/geo.db`, `data/metrics.json`.

## Vad kostade vad

| Steg | Modell | Anrop | Kostnad |
|---|---|---:|---:|
| 1. Frågor (planering) | gpt-6.1-sol | 1 | 0,04 USD |
| 2. Observation (den mätta AI:n) | gpt-6-luna + webbsök | 150 (397 sökningar) | 4,16 USD |
| 2. Avbrutet försök | gpt-6.1-terra + webbsök | 29 | 0,89 USD |
| 3. Extraktion (arbetare) | gpt-6-luna | 152 | 0,02 USD |
| 4. Klassning av källor | gpt-6-luna | 2 | 0,001 USD |
| 5. Rapportens slutsatser (granskning) | gpt-6.1-sol | 2 | 0,02 USD |
| **Totalt** | | | **≈ 5,13 USD** (tak 8 USD) |

Utan det avbrutna terra-försöket kostar en full audit av 150 svar ≈ **4,2 USD**.
Nästan allt (≈ 97 %) är webbsöket: 10 USD per 1000 sökningar plus sökresultaten som
input-tokens (~24 000 tokens per svar). Extraktion och analys är nästan gratis.

## Vad vi lärde oss

**Om metoden**
- **Bruset är stort.** När en butik syntes i ett svar på en fråga syntes den i bara 1 av 3
  körningar i 22 fall, 2 av 3 i 10 fall och 3 av 3 i 10 fall. Ett enda test per fråga
  hade gett en ganska slumpmässig bild. Andel av svar över flera körningar är rätt mått.
- **Köpintentionen styr allt.** Upptäckts- och jämförelsefrågor ger nästan bara
  Livsmedelsverket, NIH och forskning som källor, och nästan inga butiker. Pris- och
  köpfrågor är där butikerna tävlar. Framtida frågeset bör väga tyngre åt dem.
- **Kontrollskriptet funkade som tänkt:** frågesteget godkändes på första varvet, och
  loopen kunde avbrytas och startas om utan att göra om färdiga svar.
- **Modellen vi mäter spelar roll och kostar.** gpt-6.1-terra (förstavalet) har bara
  50 webbsöksanrop per dygn och 10 000 tokens/minut på kontots nuvarande nivå, så vi
  bytte till gpt-6-luna. Luna är en liten modell; svaren är bra men kan skilja sig från
  ChatGPT-appen. När kontots nivå höjs bör vi köra om med en större modell och jämföra.
- **API ≠ ChatGPT-appen.** Appen har shoppingkort, minne och personalisering som API:et
  saknar. Det vi mäter är "vad en AI med webbsök hittar och säger", inte exakt appens vy.

**Om marknaden (stickprov, tolka försiktigt)**
- Gymgrossisten (13 %), Proteinbolaget (9 %) och Svenskt Kosttillskott (7 %) syns mest.
  Sportgymbutiken (som först listades som "Gymbutiken") syns i 1 % av svaren och Myprotein i 1 %. Sportgymbutikens sajt fanns bara bland sökresultaten i 7 av 150 svar, Proteinbolagets i 56.
- Butikerna som syns är också de som **citeras som källa**: AI:n hittar en produktsida
  med pris och lager och länkar dit. Att ha sökbara produktsidor med pris, mängd och
  kilopris verkar vara själva biljetten in.
- Vitaminer och omega-3 domineras av **apotek** (Apohem, Apotea, Apotek Hjärtat), inte
  av sportbutikerna. Apotea borde vara med i konkurrentlistan för de kategorierna.
- Prisjämförelse (Prisgrisen 7 %) och testsajter (Suppskollen, Sveriges Fitness) dyker
  upp som källor: det är dit "Source Authority"-arbetet bör riktas.
- Många butiker som inte fanns i listan nämns: MM Sports, Bodylab, Sportkost, XXL,
  Hälsokraft. Nästa körning bör upptäcka butiker automatiskt i stället för att lista dem.

## Nästa steg

1. Lägg till Perplexity (nyckel + `api.perplexity.ai` i nätverkslistan) och jämför motorerna.
2. Kör om med en större OpenAI-modell när rate limit tillåter.
3. Dubbla antalet pris- och köpfrågor, och upptäck butiker automatiskt.
4. Spara mätningen veckovis för att se trender (det är där vallgraven byggs).

# Audit 1: Sportgymbutiken, 2026-12-04

30 skräddarsydda köpfrågor × 1 körning mot Gymgrossisten, Proteinbolaget, Tillskottsbolaget.
Rapport: `reports/audit-sportgymbutiken.html`.

| Steg | Kostnad |
|---|---:|
| Sortiment (luna + webbsök på butikens domän) | 0,02 USD |
| Frågor (sol) | 0,02 USD |
| 30 AI-svar (luna + webbsök, 3,1 sökningar/svar) | 0,98 USD |
| Extraktion | 0,004 USD |
| Luckor: uppslag av egna produktsidor + diagnos (luna + sol) | 0,07 USD |
| **Totalt** | **1,10 USD** |

Resultat: Sportgymbutiken 0 % synlighet, sajten hittad av sökningen i 3 % av svaren.
Proteinbolaget 23 % (hittad i 50 %), Gymgrossisten 20 %, Tillskottsbolaget 10 %.

Lärdomar:
- Luckanalysen är det som säljer. Exempel: samma Delta Nutrition PWO 380 g kostar 248 kr hos
  Sportgymbutiken och 209 kr hos Gymgrossisten, och Sportgymbutiken visar inte pris per portion
  medan AI:n använde en jämförelsesajt för just pris per dos.
- 1 körning per fråga räcker för en säljöppnare (riktningen är tydlig), men inte för att mäta effekt
  av åtgärder. Bevakningen bör köra 2–3 gånger per fråga.
- Webbsöket är nästan hela kostnaden (~0,01 USD per sökning). Vill vi under 1 USD: 26 frågor.

# v2: agentisk loop, delad panel och batch, 2026-12-04

Panel `kosttillskott`: 60 frågor × 2 körningar = 120 svar, 9 kategorier. 4,43 USD
(webbsöket är ~99 %: 0,036 USD per svar med i snitt ~3,4 sökningar).

Batch med 4 butiker på panelen, automatiska konkurrenter (Proteinbolaget, Gymgrossisten, Kronans Apotek):

| Butik | Synlighet | Kostnad | Varv |
|---|---:|---:|---|
| Sportgymbutiken | 0,8 % | 0,08 USD | godkänd direkt |
| Bodystore | 5,0 % | 0,10 USD | godkänd direkt (efter promptfix) |
| Tillskottsbolaget | 4,2 % | 0,11 USD | godkänd direkt |
| Svenskt Kosttillskott | 5,0 % | 0,20 USD | granskaren skickade tillbaka en gång |

100 butiker ≈ 4,4 USD panel + 100 × ~0,12 USD ≈ 16 USD.

Lärdomar från bygget:
- Granskaren fångade verkliga fel: "AI:n rekommenderade Gymgrossisten" när AI:n rekommenderade en
  produkt och bara länkade till butiken, och "valde bort er" när butiken bara inte nämndes.
  Skribentens instruktion har nu den distinktionen.
- Priskontrollen i kod stoppade påhittade priser, men också frågans egen budget ("under 350 kr").
  Frågans belopp räknas nu som tillåtna.
- Eval-sviten hittade en matchningsbugg (`musclehouse.se` ≠ `Musclehouse`) och ett "bra" testfall
  som faktiskt hade ett felaktigt påstående. Godkänt-gränsen är nu konkret ≥ 4, sant ≥ 4, säljande ≥ 3.
