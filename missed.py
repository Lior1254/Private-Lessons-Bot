# ===================================================
# missed.py
# כשהבוט רץ אחרי ימים שבהם לא פורסם כלום – בודק ביומן של Windows מה קרה
# (המחשב נכבה, אין חשמל, אף אחד לא התחבר ל-Windows...) ושולח הסבר ל-Discord.
# ===================================================
import os, re, csv, json, subprocess, logging
from datetime import datetime, date, timedelta

RESULTS_CSV = "logs/results.csv"
SCHED_LOG = "logs/scheduled.log"
REPORTED = "logs/missed_reported.json"
DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]

def last_real_run():
    """מתי הסתיימה הריצה האמיתית האחרונה (לפי results.csv)."""
    try:
        with open(RESULTS_CSV, encoding="utf-8-sig") as f:
            times = [r["time"] for r in csv.DictReader(f) if r.get("mode") == "real"]
        return datetime.strptime(max(times), "%Y-%m-%d %H:%M") if times else None
    except (FileNotFoundError, ValueError):
        return None

def slot_of(d, times, friday_time):
    return friday_time if d.weekday() == 4 else times[d.toordinal() % len(times)]

def missed_days(last, today, times, friday_time):
    """הימים שבין הריצה האחרונה להיום, שבהם לא היה פוסט."""
    d, out = last.date() + timedelta(days=1), []
    while d < today:
        out.append((d, slot_of(d, times, friday_time)))
        d += timedelta(days=1)
    return out

def windows_events(since):
    """אירועי חשמל/שינה/התחברות מיומן System של Windows, מ-since ועד עכשיו."""
    ps = (
        "[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
        f"$s=[datetime]'{since:%Y-%m-%dT%H:%M:%S}';"
        "$e=Get-WinEvent -FilterHashtable @{LogName='System';StartTime=$s} -ErrorAction SilentlyContinue | Where-Object {"
        " ($_.ProviderName -eq 'Microsoft-Windows-Kernel-General' -and $_.Id -in 12,13) -or"
        " ($_.ProviderName -eq 'EventLog' -and $_.Id -eq 6008) -or"
        " ($_.ProviderName -eq 'Microsoft-Windows-Power-Troubleshooter' -and $_.Id -eq 1) -or"
        " ($_.ProviderName -eq 'Microsoft-Windows-Winlogon' -and $_.Id -in 7001,7002) };"
        "@($e | ForEach-Object { @{t=$_.TimeCreated.ToString('s'); id=$_.Id; m=$_.Message} }) | ConvertTo-Json -Compress"
    )
    out = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, timeout=90,
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout.decode("utf-8", "replace")
    items = json.loads(out) if out.strip() else []
    if isinstance(items, dict): items = [items]
    return sorted(({"t": datetime.fromisoformat(i["t"]), "id": i["id"], "m": i["m"] or ""} for i in items),
                  key=lambda x: x["t"])

def bot_starts(since):
    """מתי scheduled_run התחיל (לפי scheduled.log) – כדי לדעת אם הבוט רץ כשהמחשב התעורר."""
    starts = []
    try:
        with open(SCHED_LOG, encoding="utf-8") as f:
            for line in f:
                if "התחלה" in line:
                    try: t = datetime.strptime(line[:19], "%Y-%m-%d %H:%M:%S")
                    except ValueError: continue
                    if t >= since: starts.append(t)
    except FileNotFoundError: pass
    return starts

def story(events, starts):
    """הופך את אירועי Windows לרשימה קריאה + מה הסיבות שנמצאו."""
    fmt = lambda t: f"{DAYS[t.weekday()]} {t:%d/%m %H:%M}"
    rows, causes, logged_in, shutdown = [], set(), True, None      # rows = (מתי זה קרה, טקסט)
    add = lambda t, text: rows.append((t, f"• {fmt(t)} — {text}"))
    for e in events:
        t, i, m = e["t"], e["id"], e["m"]
        if i == 6008:   # נכתב רק אחרי ההפעלה מחדש – לוקחים את הזמן האמיתי מתוך ההודעה
            mm = re.search(r"at (\d{1,2}):(\d{2}):\d{2} on \D*?(\d{1,2})\D*?(\d{1,2})\D*?(\d{4})", m)
            try: when = datetime(int(mm.group(5)), int(mm.group(4)), int(mm.group(3)), int(mm.group(1)), int(mm.group(2)))
            except Exception: when = t - timedelta(seconds=30)
            add(when, "💥 the PC turned off suddenly (power cut or crash)"); causes.add("power")
        elif i == 13:
            add(t, "⏻ the PC was shut down"); shutdown = (t, len(rows) - 1)
        elif i == 12:
            if shutdown and (t - shutdown[0]).total_seconds() < 300:   # כיבוי והדלקה תוך 5 דק' = הפעלה מחדש
                rows.pop(shutdown[1]); add(t, "🔄 Windows restarted")
            else:
                if shutdown: causes.add("off")
                add(t, "🔌 Windows started again")
            shutdown, logged_in = None, False
        elif i == 7001:
            add(t, "👤 you logged in to Windows"); logged_in = True
        elif i == 7002:
            add(t, "👤 you logged out of Windows"); logged_in = False
        elif i == 1 and re.search(r"Wake Source:.*(Timer|Wake Alarm)", m):
            if any(abs((s - t).total_seconds()) < 20 * 60 for s in starts):
                continue                          # הבוט רץ – התעוררות רגילה
            if not logged_in:
                add(t, "⏰ Windows woke the PC for the bot, but nobody was logged in, so the bot couldn't start")
                causes.add("login")
            else:
                add(t, "⏰ Windows woke the PC for the bot, but the bot didn't start"); causes.add("unknown")
    if shutdown: causes.add("off")      # כובה ולא נדלק מאז
    rows.sort(key=lambda r: r[0])
    return [text for _, text in rows], causes

FIXES = {
    "power": "If the PC keeps turning off suddenly, check the power cable and power strip.",
    "off": "Leave the PC in **Sleep**, not shut down.",
    "login": "After a power cut or restart, **log in to Windows** – the bot can't run until you do.",
    "unknown": "Double-click **check_task.bat** and show `logs/task_check.txt` to Claude.",
}

def check_and_report(config, send):
    """נקרא בתחילת כל ריצה מתוזמנת. שולח ל-Discord פעם אחת על כל רצף ימים שהתפספסו."""
    last = last_real_run()
    if not last: return
    sched = config.get("schedule", {})
    days = missed_days(last, date.today(), sched.get("times", ["16:30", "20:30"]), sched.get("friday_time", "12:30"))
    if not days: return
    try:
        with open(REPORTED, encoding="utf-8") as f:
            if json.load(f).get("until") >= days[-1][0].isoformat(): return   # כבר דיווחנו
    except (FileNotFoundError, ValueError, TypeError): pass

    try: lines, causes = story(windows_events(last), bot_starts(last))
    except Exception as e:
        logging.info(f"missed: לא הצלחתי לקרוא את יומן Windows ({e})"); lines, causes = [], set()
    if not lines:
        lines = ["• Windows' records show no power cut, shutdown or restart in this time."]
        causes.add("unknown")
    missed = ", ".join(f"{DAYS[d.weekday()]} {d:%d/%m} ({s})" for d, s in days)
    text = (f"⚠️ **Missed runs** – no posts on: {missed}\n"
            f"Last run: {DAYS[last.weekday()]} {last:%d/%m %H:%M}\n\n"
            f"**What happened (from Windows' records):**\n" + "\n".join(lines[:15]) + "\n\n"
            f"**How to fix:** " + " ".join(FIXES[c] for c in ("power", "off", "login", "unknown") if c in causes))
    if send(text):
        with open(REPORTED, "w", encoding="utf-8") as f:
            json.dump({"until": days[-1][0].isoformat()}, f)
    return text
