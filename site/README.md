# Landningssida: gratis AI-synlighetskoll

Varumärke (förslag, ej beslutat): **Kenning**, "AI search studio". Palett: ink #0E1A16, paper #F4F1EA,
fjord #1F4D45, signal #FF5A1F. Typsnitt: Inter Tight, Instrument Serif (kursiv betoning), Inter, JetBrains Mono.
Brandbeslut står i kommentaren överst i `<style>`.

Konverteringssida vars huvudmål är att beställa gratiskollen (butikens adress, e-post,
upp till 3 konkurrenter). Visar prisstegen enligt erbjudande v1 (Growth dolt tills vidare).

**Inte publicerad.** Viktor godkänner sidan innan den går live.

```bash
python site/server.py        # http://127.0.0.1:8000
```

- `index.html`: hela sidan (CSS och JS inline). Namn, kontakt och endpoint ändras i
  `SITE` längst ner i filen. `endpoint: null` = förhandsvisning utan att något skickas.
- `server.py`: stub för `POST /api/audit-request`. Validerar, sparar i
  `data/leads/requests.jsonl` (ignoreras av git) med ett färdigt `audit_cmd` för
  `audit.py`, och skickar vidare till `AUDIT_WEBHOOK_URL` om den är satt.

## Före lansering

- Bestäm namn och köp domän. Byt `brand`/`contact` i `SITE`, `<title>`, meta och FAQ-svaret "Vad betyder Kenning?" om namnet ändras.
- Kontrollera att leveranslöftet "inom två arbetsdagar" går att hålla.
- Exemplet är anonymiserat (butiken och konkurrenterna i staplarna). AI-svaret visas
  ordagrant och nämner Gymgrossisten och Styrkezonen som källor.
- Lägg till integritetspolicy och företagsuppgifter (org.nr) i sidfoten.
- Self-hosta typsnitten i stället för Google Fonts (GDPR).
- Driftsätt servern bakom HTTPS, eller byt endpoint mot en webhook.
