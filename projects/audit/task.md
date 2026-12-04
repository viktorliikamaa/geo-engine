# Kontrakt: gratis AI-synlighetsaudit

## Indata
- Butik: namn + domän (t.ex. Sportgymbutiken, sportgymbutiken.se)
- Konkurrenter: 3 st (namn=domän), eller tomt = väljs automatiskt (de 3 butiker AI:n nämner oftast)
- Panel: frågor + AI-svar för branschen. Antingen delad (batch, `--panel kosttillskott`) eller
  skräddarsydd för butiken (enskild audit).

## Utdata
- `audit.json` enligt `schema.json`
- `report.html`: svensk säljrapport där varje påstående visar det sparade AI-svaret ordagrant
- `progress.json`: vilket steg, status, kostnad

## Klart när (kontrolleras i kod, check.py)
1. Butikens sortiment har minst 3 kategorier, minst 1 matchar panelens kategorier.
2. Exakt 3 konkurrenter, alla med poäng.
3. Poäng (synlighet, köpnära synlighet, hittad i sökning, citerad) finns för butiken och alla konkurrenter.
4. 3 luckor (färre bara om butiken syns överallt). Varje lucka har:
   - ett citat som finns ordagrant i ett sparat AI-svar,
   - bara priser (kr) som står i AI-svaren eller i uppslaget av butikens egen sida,
   - 2–3 åtgärder.
5. Sammanfattningens procenttal stämmer med de uträknade poängen (±1).
6. Granskaren (separat modell) godkänner mot `rubric.md`: inga blockerande fel, konkret och sant ≥ 4, säljande ≥ 3.
7. `audit.json` validerar mot `schema.json` och rapporten innehåller butikens namn och inga None/nan.

## Gränser
- Max 3 varv per steg. Granskaren får skicka tillbaka till luckorna en gång.
- Kostnadstak per audit: 1,20 USD (skräddarsydd) eller 0,25 USD (från delad panel).
- Når en audit inte "klart": status `needs_human`, inget skickas till kunden.
