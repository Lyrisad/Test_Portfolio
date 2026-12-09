"""Choisit le script a lancer d'apres planning.json (ecrit par index.html).

- Lancement manuel : on prend le script choisi dans le menu.
- Lancement planifie (toutes les 10 min) : on prend le dernier evenement du jour
  dont l'heure est passee (debut -> bash1, fin -> bash2), s'il n'a pas deja ete fait.
Ecrit `script` et `key` dans GITHUB_OUTPUT (vides = rien a lancer).
"""
import json
import os
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

STATE = ".github/state/done.txt"


def output(script="", key=""):
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as f:
        f.write(f"script={script}\nkey={key}\n")
    print(f"script={script or '(rien)'} key={key or '-'}")


def main():
    if os.environ.get("EVENT") == "workflow_dispatch":
        return output(os.environ.get("INPUT") or "bash1")

    try:
        with open("planning.json", encoding="utf-8-sig") as f:
            planning = json.load(f)
    except FileNotFoundError:
        return output()

    now = datetime.now(ZoneInfo(planning.get("timezone", "Europe/Paris")))
    monday = (now - timedelta(days=now.weekday())).date().isoformat()
    week = planning.get("weeks", {}).get(monday) or {}
    if not week.get("active"):
        return output()

    days = week.get("days") or []
    day = days[now.weekday()] if now.weekday() < len(days) else None
    if not day or day.get("off") or not day.get("start") or not day.get("end"):
        return output()
    if day["start"] >= day["end"]:  # jour de repos
        return output()

    today = now.date().isoformat()
    due = [(t, s) for t, s in ((day["start"], "bash1"), (day["end"], "bash2"))
           if t <= now.strftime("%H:%M")]
    if not due:
        return output()

    script = due[-1][1]
    key = f"{today}-{script}"
    done = open(STATE, encoding="utf-8-sig").read().split() if os.path.exists(STATE) else []
    if key in done:
        return output()
    output(script, key)


main()
