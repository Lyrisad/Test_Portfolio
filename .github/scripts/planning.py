"""Choisit le script a lancer d'apres planning.json (ecrit par index.html).

- Lancement manuel : on prend le script choisi dans le menu.
- Lancement planifie (toutes les 10 min) : on prend le dernier evenement du jour
  dont l'heure est passee (debut -> bash1, fin -> bash2), s'il n'a pas deja ete fait.

Format de planning.json :
  {"timezone": "Europe/Paris", "active": true,
   "days": [{"on": true, "start": "09:00", "end": "17:00"}, ...7 jours, lundi d'abord],
   "skip": ["2026-12-25", ...]}
(L'ancien format {"weeks": {"AAAA-MM-JJ": {"active", "days"}}} reste accepte.)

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


def today_hours(planning, now):
    """Renvoie (debut, fin) du jour, ou None si rien n'est prevu aujourd'hui."""
    if "days" in planning:  # planning type, repete chaque semaine
        if not planning.get("active") or now.date().isoformat() in planning.get("skip", []):
            return None
        days = planning["days"]
        day = days[now.weekday()] if now.weekday() < len(days) else None
        if not day or not day.get("on"):
            return None
    else:  # ancien format : un planning par semaine
        monday = (now - timedelta(days=now.weekday())).date().isoformat()
        week = planning.get("weeks", {}).get(monday) or {}
        if not week.get("active"):
            return None
        days = week.get("days") or []
        day = days[now.weekday()] if now.weekday() < len(days) else None
        if not day or day.get("off"):
            return None
    start, end = day.get("start"), day.get("end")
    if not start or not end or start >= end:
        return None
    return start, end


def main():
    if os.environ.get("EVENT") == "workflow_dispatch":
        return output(os.environ.get("INPUT") or "bash1")

    try:
        with open("planning.json", encoding="utf-8-sig") as f:
            planning = json.load(f)
    except FileNotFoundError:
        return output()

    now = datetime.now(ZoneInfo(planning.get("timezone", "Europe/Paris")))
    hours = today_hours(planning, now)
    if not hours:
        return output()

    due = [s for t, s in zip(hours, ("bash1", "bash2")) if t <= now.strftime("%H:%M")]
    if not due:
        return output()

    script = due[-1]
    key = f"{now.date().isoformat()}-{script}"
    done = open(STATE, encoding="utf-8-sig").read().split() if os.path.exists(STATE) else []
    if key in done:
        return output()
    output(script, key)


main()
