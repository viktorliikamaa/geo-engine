"""Enkel lokal server för landningssidan + stub för beställningar av gratis audit.

    python site/server.py              # http://localhost:8000
    python site/server.py --port 8080

POST /api/audit-request tar emot formulärets JSON, validerar det och sparar en rad
i data/leads/requests.jsonl (ignoreras av git). Varje rad har ett färdigt
`audit_cmd` som kan köras direkt med audit.py. Om miljövariabeln AUDIT_WEBHOOK_URL
är satt skickas beställningen även dit (t.ex. Zapier/Make/Slack) så att motorn kan
kopplas på senare utan att sidan ändras.

Bara standardbiblioteket. Inte tänkt för publik drift som den är: lägg den bakom en
riktig host (eller byt endpoint i index.html mot en webhook) innan sidan går live.
"""
import argparse
import json
import os
import re
import urllib.request
from datetime import datetime, timezone
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

SITE_DIR = Path(__file__).resolve().parent
ROOT = SITE_DIR.parent
LEADS = ROOT / "data" / "leads" / "requests.jsonl"
MAX_BODY = 8 * 1024

DOMAIN_RE = re.compile(r"^[a-z0-9åäö-]+(\.[a-z0-9åäö-]+)+$")
EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


def clean_domain(value: str) -> str:
    v = (value or "").strip().lower()
    v = re.sub(r"^https?://", "", v)
    v = re.sub(r"^www\.", "", v)
    return re.split(r"[/?#]", v, 1)[0]


def store_name(domain: str) -> str:
    """sportgymbutiken.se -> Sportgymbutiken (namn till audit.py)."""
    return domain.split(".")[0].replace("-", " ").title().replace(" ", "")


def validate(data: dict) -> tuple[dict | None, str | None]:
    if not isinstance(data, dict):
        return None, "fel format"
    if data.get("website"):  # honeypot
        return None, "spam"
    store = clean_domain(str(data.get("store_url", "")))
    email = str(data.get("email", "")).strip()
    comps = data.get("competitors") or []
    if not isinstance(comps, list):
        return None, "competitors måste vara en lista"
    comps = [clean_domain(str(c)) for c in comps if str(c).strip()][:3]
    if not DOMAIN_RE.match(store):
        return None, "ogiltig butiksadress"
    if not EMAIL_RE.match(email) or len(email) > 200:
        return None, "ogiltig e-post"
    if any(not DOMAIN_RE.match(c) for c in comps):
        return None, "ogiltig konkurrent"
    cmd = ["python audit.py", f"--store {store_name(store)}", f"--domain {store}"]
    cmd += [f"--competitor {store_name(c)}={c}" for c in comps]
    return {
        "received_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "store_url": store,
        "email": email,
        "competitors": comps,
        "status": "new",
        "audit_cmd": " ".join(cmd),
    }, None


def forward(lead: dict) -> None:
    url = os.environ.get("AUDIT_WEBHOOK_URL")
    if not url:
        return
    req = urllib.request.Request(url, data=json.dumps(lead).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    try:
        urllib.request.urlopen(req, timeout=10).close()
    except Exception as e:  # beställningen är redan sparad lokalt
        print(f"webhook misslyckades: {e}")


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=str(SITE_DIR), **kw)

    def _json(self, code: int, body: dict) -> None:
        raw = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_POST(self):
        if self.path != "/api/audit-request":
            return self._json(404, {"ok": False, "error": "finns inte"})
        n = int(self.headers.get("Content-Length") or 0)
        if n <= 0 or n > MAX_BODY:
            return self._json(400, {"ok": False, "error": "fel storlek"})
        try:
            data = json.loads(self.rfile.read(n))
        except json.JSONDecodeError:
            return self._json(400, {"ok": False, "error": "ogiltig JSON"})
        lead, error = validate(data)
        if error == "spam":
            return self._json(200, {"ok": True})
        if error:
            return self._json(400, {"ok": False, "error": error})
        LEADS.parent.mkdir(parents=True, exist_ok=True)
        with LEADS.open("a", encoding="utf-8") as f:
            f.write(json.dumps(lead, ensure_ascii=False) + "\n")
        forward(lead)
        print(f"ny beställning: {lead['store_url']} -> {lead['audit_cmd']}")
        return self._json(200, {"ok": True})


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--port", type=int, default=8000)
    p.add_argument("--host", default="127.0.0.1")
    a = p.parse_args()
    print(f"Sidan: http://{a.host}:{a.port}  ·  beställningar sparas i {LEADS}")
    ThreadingHTTPServer((a.host, a.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
