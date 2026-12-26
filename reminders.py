# ===================================================
# reminders.py
# תזכורות ל-Discord אחרי ריצה מתוזמנת:
# 1. פעם בשבוע (הריצה הראשונה מיום ראשון) – "פנה אליך מישהו?" לסטטיסטיקה (logs/leads.csv)
# 2. בתאריכים מ-config.json ("reminders") – מתי להחליף טקסטים ותמונה (ראה CONTENT_PLAN.md)
# זוכר מה כבר נשלח ב-logs/reminders.json
# ===================================================
import json
from datetime import date, timedelta

STATE = "logs/reminders.json"
LEADS_TEXT = ("📋 **Weekly check** – did anyone message you this week?\n"
              "Tell Claude for each person: the **date**, **where they saw you** (which group / Facebook / a friend), "
              "**subject + grade**, and **did they book a lesson**. No names or phone numbers needed.\n"
              "If nobody did, tell Claude that too – it counts.")

def week_start(d):
    """יום ראשון של השבוע."""
    return d - timedelta(days=(d.weekday() + 1) % 7)

def due(config, today):
    try:
        with open(STATE, encoding="utf-8") as f: state = json.load(f)
    except (FileNotFoundError, ValueError): state = {}
    out = []
    week = week_start(today).isoformat()
    if state.get("leads_week") != week:
        out.append(("leads_week", week, LEADS_TEXT))
    done = state.get("done", [])
    for r in config.get("reminders", []):
        if r["date"] <= today.isoformat() and r["date"] not in done:
            out.append(("done", r["date"], f"📅 **Content switch** – {r['text']}\nThe full plan is in `CONTENT_PLAN.md`."))
    return out, state

def send_due(config, send, today=None):
    out, state = due(config, today or date.today())
    for key, value, text in out:
        if not send(text): continue
        if key == "done": state.setdefault("done", []).append(value)
        else: state[key] = value
        with open(STATE, "w", encoding="utf-8") as f: json.dump(state, f)
