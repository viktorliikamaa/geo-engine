"""Läser och skriver lessons.md. Stegen läser 'Regler för nästa körning'."""
from pathlib import Path

PATH = Path(__file__).resolve().parent / "lessons.md"


def rules():
    if not PATH.exists():
        return ""
    t = PATH.read_text()
    if "## Regler för nästa körning" not in t:
        return ""
    sect = t.split("## Regler för nästa körning", 1)[1].split("\n## ", 1)[0].strip()
    return "Lärdomar från tidigare körningar (följ dem):\n" + sect if sect else ""
