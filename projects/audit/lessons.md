# Lärdomar

Skrivs av `python geo.py nightly`. Senast: 2026-12-04.

## Regler för nästa körning
- Prioritera transaction (100 %), recommendation (95 %) och price (90 %) framför comparison (30 %) när målet är fler svar som nämner butiker.
- Kontrollera lucka 0 före review; ”review: lucka 0” förekom som kontrollfel 1 gång.
- Ange tydligt procenttalens nämnare och skilj hela mätningen från utvalda svar; granskaranmärkningar om dessa otydligheter förekom vardera 1 gång.
- Beskriv bara vad bevisen visar i luckor och rapporter; formuleringarna om aktivt bortval och saknat leveransbesked fick vardera 1 granskaranmärkning.
- Behåll ett varv per steg som utgångspunkt, utan extra standardvarv: snittet var 1,0 i samtliga steg och 4 av 4 audits godkändes till 0,123 USD per godkänd audit.

## Siffror

```json
{
 "audits": 4,
 "godkända": 4,
 "needs_human": 0,
 "kostnad_per_godkänd_audit_usd": 0.123,
 "snitt_varv_per_steg": {
  "assortment": 1.0,
  "competitors": 1.0,
  "score": 1.0,
  "gaps": 1.0,
  "review": 1.0,
  "report": 1.0
 },
 "vanligaste_kontrollfel": [
  [
   "review: lucka 0",
   1
  ]
 ],
 "vanligaste_granskarfel": [
  [
   "Procentsiffrorna stämmer med tabellen, men sammanfattningen säger inte att de ko",
   1
  ],
  [
   "”AI:n valde bort er” antyder ett aktivt bortval. Det sparade svaret visar bara a",
   1
  ],
  [
   "Rubriken säger att leveransbesked saknas, men beviset visar bara att leveransfäl",
   1
  ],
  [
   "Procentsiffrorna stämmer med poängtabellen, men ”av svaren” gör det inte tydligt",
   1
  ],
  [
   "Sammanfattningen säger att relevanta produkter fanns på sajten men förklarar int",
   1
  ],
  [
   "Procentsiffrorna stämmer med poängunderlaget, men sammanfattningen säger inte at",
   1
  ],
  [
   "Texten redovisar både dos och lagerstatus korrekt, men skiljer inte tydligt mell",
   1
  ],
  [
   "Sammanfattningen skiljer inte tydligt på hela mätningen och de tre utvalda svare",
   1
  ]
 ],
 "granskaren_skickade_tillbaka": 1,
 "andel_svar_med_butik_per_intention_procent": {
  "recommendation": 95,
  "transaction": 100,
  "price": 90,
  "alternative": 78,
  "comparison": 30
 }
}
```
