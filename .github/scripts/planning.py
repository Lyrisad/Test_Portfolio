"""Choisit le script a lancer d'apres planning.json (ecrit par index.html).

- Lancement manuel : on prend le script choisi dans le menu.
- Lancement planifie (cron GitHub, ou reveil externe avec script=auto) : on prend le dernier evenement du jour
  dont l'heure est passee (debut -> bash1, fin -> bash2), s'il n'a pas deja ete fait.

Format de planning.json (un planning par semaine, cle = date du lundi) :
  {"timezone": "Europe/Paris", "active": true,
   "weeks": {"2026-12-07": {"days": [{"on": true, "start": "09:00", "end": "17:00"},
                                     ...7 jours, lundi d'abord]}}}
(Les anciens formats restent acceptes : jours avec "off", semaines avec "active",
 ou un planning unique "days" + "skip" repete chaque semaine.)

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
    if planning.get("active") is False:  # interrupteur general coupe
        return None
    if "weeks" in planning:  # un planning par semaine
        monday = (now - timedelta(days=now.weekday())).date().isoformat()
        week = planning["weeks"].get(monday) or {}
        if week.get("active") is False:
            return None
        days = week.get("days") or []
    else:  # ancien format : planning unique repete chaque semaine
        if now.date().isoformat() in planning.get("skip", []):
            return None
        days = planning.get("days") or []
    day = days[now.weekday()] if now.weekday() < len(days) else None
    if not day or not day.get("on", not day.get("off", False)):
        return None
    start, end = day.get("start"), day.get("end")
    if not start or not end or start >= end:
        return None
    return start, end


KEEP_DAYS = 60
ARCHIVE = ".github/state/archive"


def git_commit(paths, message):
    import subprocess
    git = lambda *a: subprocess.run(["git", *a], check=False)
    git("config", "user.name", "github-actions[bot]")
    git("config", "user.email", "41898282+github-actions[bot]@users.noreply.github.com")
    git("add", *paths)
    git("commit", "-q", "-m", message)
    git("pull", "-q", "--rebase", "origin", "main")
    git("push", "-q", "origin", "HEAD:main")


def rotate(today):
    """Garde le carnet leger : les lancements de plus de KEEP_DAYS jours partent dans
    archive/AAAA-MM.txt (lus par la page a la demande) et les rappels passes sont effaces."""
    if not os.path.exists(STATE):
        return
    with open(STATE, encoding="utf-8-sig") as f:
        lines = [l.strip() for l in f if l.strip()]
    cutoff, today_s = (today - timedelta(days=KEEP_DAYS)).isoformat(), today.isoformat()
    keep, old = [], {}
    for line in lines:
        key = line.split()[0]
        if "-pre-" in key:
            if key[:10] >= today_s:
                keep.append(line)
        elif key[:10] < cutoff:
            old.setdefault(key[:7], []).append(line)
        else:
            keep.append(line)
    if len(keep) == len(lines):
        return
    os.makedirs(ARCHIVE, exist_ok=True)
    for month, rows in old.items():
        with open(f"{ARCHIVE}/{month}.txt", "a", encoding="utf-8") as f:
            f.write("\n".join(rows) + "\n")
    with open(STATE, "w", encoding="utf-8") as f:
        f.write("\n".join(keep) + ("\n" if keep else ""))
    print(f"Carnet range : {sum(map(len, old.values()))} lancement(s) archive(s), {len(lines) - len(keep) - sum(map(len, old.values()))} rappel(s) efface(s)")
    git_commit([STATE, ARCHIVE] if old else [STATE], "Rangement du carnet")


def main():
    try:
        rotate(datetime.now(ZoneInfo("Europe/Paris")).date())
    except Exception as e:  # le rangement ne doit jamais bloquer un lancement
        print(f"Rangement impossible : {e}")
    # Lancement manuel (bash1/bash2). "auto" = appel du reveil externe : on suit le planning.
    # Le lancement manuel est note lui aussi (pour le journal de la page).
    if os.environ.get("EVENT") == "workflow_dispatch" and os.environ.get("INPUT") != "auto":
        script = os.environ.get("INPUT") or "bash1"
        today = datetime.now(ZoneInfo("Europe/Paris")).date().isoformat()
        return output(script, f"{today}-{script}")

    try:
        with open("planning.json", encoding="utf-8-sig") as f:
            planning = json.load(f)
    except FileNotFoundError:
        return output()

    now = datetime.now(ZoneInfo(planning.get("timezone", "Europe/Paris")))
    hours = today_hours(planning, now)
    if not hours:
        return output()
    try:
        prenotify(hours, now)
    except Exception as e:  # une notification ratee ne doit jamais bloquer un lancement
        print(f"Pre-notification impossible : {e}")

    due = [s for t, s in zip(hours, ("bash1", "bash2")) if t <= now.strftime("%H:%M")]
    if not due:
        return output()

    script = due[-1]
    planned = hours[0] if script == "bash1" else hours[1]
    key = f"{now.date().isoformat()}-{script}"
    if already_done(key, planned, now.tzinfo):
        return output()
    output(script, key)


def prenotify(hours, now, lead=10):
    """Previent sur le telephone (ntfy) ~10 min avant une entree / sortie prevue.
    Une ligne "<cle>-pre-HHMM" dans le carnet evite d'envoyer deux fois le meme rappel."""
    import subprocess, urllib.request
    topic = os.environ.get("NTFY_TOPIC")
    if not topic:
        return
    lines = open(STATE, encoding="utf-8-sig").read().split() if os.path.exists(STATE) else []
    for planned, script in zip(hours, ("bash1", "bash2")):
        h, m = map(int, planned.split(":"))
        left = (now.replace(hour=h, minute=m, second=0, microsecond=0) - now).total_seconds() / 60
        if not 0 < left <= lead:
            continue
        key = f"{now.date().isoformat()}-{script}"
        marker = f"{key}-pre-{planned.replace(':', '')}"
        if marker in lines or already_done(key, planned, now.tzinfo):
            continue
        what = "Entrée" if script == "bash1" else "Sortie"
        body = {"topic": topic, "title": f"{what} dans {max(1, round(left))} min",
                "message": f"{what} prévue à {planned}, via Cloudflare WARP.",
                "tags": ["alarm_clock"], "priority": 3}
        req = urllib.request.Request("https://ntfy.sh/", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=20)
        print(f"Rappel envoye : {what} a {planned}")
        os.makedirs(os.path.dirname(STATE), exist_ok=True)
        with open(STATE, "a", encoding="utf-8") as f:
            f.write(marker + "\n")
        git_commit([STATE], f"Rappel envoye : {marker}")


def already_done(key, planned, tz):
    """Vrai si ce lancement a deja ete fait aujourd'hui A PARTIR de l'heure prevue
    (si l'horaire est deplace plus tard dans la journee, on relance)."""
    if not os.path.exists(STATE):
        return False
    with open(STATE, encoding="utf-8-sig") as f:
        for line in f:
            parts = line.split()
            if not parts or parts[0] != key:
                continue
            if len(parts) < 2:  # ancienne ligne sans heure
                return True
            try:
                at = datetime.fromisoformat(parts[1]).astimezone(tz).strftime("%H:%M")
            except ValueError:
                return True
            if at >= planned:
                return True
    return False


main()
