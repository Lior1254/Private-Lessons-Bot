# ===================================================
# scheduled_run.py
# מורץ ע"י מתזמן המשימות של Windows (setup_schedule.bat).
# 1. Windows מעיר את המחשב משינה בשעה שנקבעה
# 2. הבוט מעלה את הפוסטים (אם היום זו השעה של היום)
# 3. אם המחשב היה ריק כשהתחלנו ועדיין אף אחד לא נוגע בו – מחזיר אותו לשינה
# ===================================================
import os, sys, time, ctypes, logging
from datetime import datetime

os.chdir(os.path.dirname(os.path.abspath(__file__)))
os.environ["BOT_SCHEDULED"] = "1"
TEST = "--test" in sys.argv          # בדיקת שינה: קבוצות דמו בלבד
if TEST: os.environ["BOT_DEMO"] = "1"

# pythonw אין חלון – כל ההדפסות של הבוט נשמרות לקובץ
os.makedirs("logs", exist_ok=True)
sys.stdout = sys.stderr = open("logs/scheduled_output.log", "a", encoding="utf-8", buffering=1)
print(f"\n===== {datetime.now():%d/%m/%Y %H:%M:%S} =====")

from bot import load_config, run_post_safe, is_todays_slot

log = logging.getLogger("scheduled")
fh = logging.FileHandler("logs/scheduled.log", encoding="utf-8")
fh.setFormatter(logging.Formatter("%(asctime)s - %(message)s"))
log.addHandler(fh); log.setLevel(logging.INFO); log.propagate = False

IDLE_AT_START_SEC = 120   # אם אף אחד לא נגע במחשב 2 דק' – כנראה Windows העיר אותו בשבילנו
IDLE_AT_END_SEC = 300     # מחזירים לשינה רק אם אף אחד לא נגע במחשב ב-5 הדקות האחרונות

def idle_seconds():
    """כמה שניות עברו מאז שמישהו נגע בעכבר/מקלדת."""
    if sys.platform != "win32": return 0
    class LASTINPUTINFO(ctypes.Structure):
        _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]
    lii = LASTINPUTINFO(); lii.cbSize = ctypes.sizeof(lii)
    ctypes.windll.user32.GetLastInputInfo(ctypes.byref(lii))
    return (ctypes.windll.kernel32.GetTickCount() - lii.dwTime) / 1000

def go_to_sleep():
    # Sleep רגיל (לא Hibernate): hibernate=False, force=False, wakeup events מותרים
    ctypes.windll.powrprof.SetSuspendState(False, False, False)

def current_slot_index(times):
    """לאיזו שעה ברשימה הכי קרובה השעה עכשיו."""
    now = datetime.now()
    mins = now.hour * 60 + now.minute
    diffs = [abs(mins - (int(t.split(":")[0]) * 60 + int(t.split(":")[1]))) for t in times]
    return diffs.index(min(diffs))

def wait_for_internet(max_seconds=180):
    """אחרי התעוררות משינה ה-WiFi לוקח זמן להתחבר. מחכים עד 3 דקות לפני שמתחילים."""
    import urllib.request
    start = time.time()
    while time.time() - start < max_seconds:
        try:
            urllib.request.urlopen("https://www.facebook.com", timeout=10)
            return True
        except Exception:
            time.sleep(10)
    return False

def ran_today():
    """האם כבר הייתה היום ריצה אמיתית (לפי logs/results.csv)."""
    import csv
    today = datetime.now().strftime("%Y-%m-%d")
    try:
        with open("logs/results.csv", encoding="utf-8-sig") as f:
            return any(r["mode"] == "real" and r["time"].startswith(today) for r in csv.DictReader(f))
    except FileNotFoundError:
        return False

def today_summary():
    """סיכום קצר של הריצה של היום, נשלח עם האות ל-healthchecks.io."""
    import csv, collections
    today = datetime.now().strftime("%Y-%m-%d")
    try:
        with open("logs/results.csv", encoding="utf-8-sig") as f:
            c = collections.Counter(r["status"] for r in csv.DictReader(f)
                                    if r["mode"] == "real" and r["time"].startswith(today))
        return f"{datetime.now():%d/%m %H:%M} | " + " · ".join(f"{k} {v}" for k, v in c.most_common())
    except Exception as e:
        return f"summary failed: {e}"

def done_today():
    """האם הריצה של היום הגיעה עד הסוף (bot.mark_run_done). ריצה שנקטעה באמצע (המחשב נכבה/נרדם) לא נחשבת."""
    import json
    try:
        with open("logs/run_done.json", encoding="utf-8") as f:
            return json.load(f).get("date") == datetime.now().strftime("%Y-%m-%d")
    except (FileNotFoundError, ValueError):
        return False

MAX_TRIES_PER_DAY = 3   # שלא ינסה שוב ושוב בכל התעוררות אם יש בעיה קבועה (למשל התנתקות מפייסבוק)

def tries_today(add=False):
    import json
    today, path = datetime.now().strftime("%Y-%m-%d"), "logs/run_tries.json"
    try:
        with open(path, encoding="utf-8") as f: d = json.load(f)
    except (FileNotFoundError, ValueError): d = {}
    n = d.get("n", 0) if d.get("date") == today else 0
    if add:
        n += 1
        with open(path, "w", encoding="utf-8") as f: json.dump({"date": today, "n": n}, f)
    return n

def take_lock():
    """רק עותק אחד של הבוט בכל רגע (המשימה הרגילה + משימת ההשלמה יכולות להתחיל יחד).
    הנעילה משתחררת לבד כשהתהליך נגמר – גם אם המחשב נכבה באמצע."""
    import msvcrt
    f = open("logs/run.lock", "w")
    try:
        msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        return f
    except OSError:
        f.close(); return None

def should_post(times, friday_time="12:30"):
    """מפרסמים אם השעה של היום כבר הגיעה והריצה של היום עוד לא הגיעה עד הסוף.
    ככה ריצה שהתפספסה (מחשב כבוי) או נקטעה באמצע מתבצעת/ממשיכה ברגע שהמחשב נדלק או מתעורר –
    רק לקבוצות שעוד לא קיבלו פוסט (הבוט מדלג על קבוצות שפורסמו ב-14 השעות האחרונות).
    ביום שישי – תמיד מוקדם (friday_time), לפני כניסת שבת."""
    now = datetime.now()
    slot = friday_time if now.weekday() == 4 else times[now.date().toordinal() % len(times)]
    h, m = map(int, slot.split(":"))
    # עד 75 דק' לפני השעה עדיין נחשב "השעה של היום" (למשל אם Windows הזיז את השעה בשינוי שעון חורף/קיץ)
    return now.hour * 60 + now.minute >= h * 60 + m - 75 and not done_today()

# שיעור האנגלית היומי של ליאור בטלגרם (פרויקט lior_writing_log). רץ יחד עם הבוט כי הבוט מעיר
# את המחשב כל יום. --auto שולח לכל היותר שיעור אחד ביום, אז אין כפילות עם המשימה
# "Lior writing lesson". קודם הענף lessons (worktree), ואחרי המיזוג – התיקייה הראשית.
LESSONS_SCRIPTS = [os.path.expanduser(r"~\lior_writing_log_lessons\coach\lessons.py"),
                   os.path.expanduser(r"~\lior_writing_log\coach\lessons.py")]

def send_english_lesson(woke_for_us):
    import subprocess
    script = next((p for p in LESSONS_SCRIPTS if os.path.exists(p)), None)
    if not script:
        log.info("שיעור אנגלית: lessons.py לא נמצא – מדלג")
        return
    cmd = [sys.executable, "-I", script, "--auto"]
    flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    if woke_for_us:
        # המחשב יחזור לשינה: שולחים ולא מחכים לתשובות בחידון (הן נקראות בריצה הבאה)
        r = subprocess.run(cmd + ["--no-wait"], cwd=os.path.dirname(script),
                           creationflags=flags, timeout=15 * 60)
        log.info(f"שיעור אנגלית: נשלח/נבדק (קוד {r.returncode})")
    else:
        # מישהו ליד המחשב: רץ ברקע ומחכה עד 30 דק' לתשובות, כדי שתשובה לא נכונה תקבל שאלה נוספת מיד
        try:
            subprocess.Popen(cmd, cwd=os.path.dirname(script),
                             creationflags=flags | subprocess.DETACHED_PROCESS
                             | subprocess.CREATE_BREAKAWAY_FROM_JOB)
        except OSError:
            subprocess.Popen(cmd, cwd=os.path.dirname(script),
                             creationflags=flags | subprocess.DETACHED_PROCESS)
        log.info("שיעור אנגלית: הופעל ברקע")

def main():
    config = load_config()
    times = config.get("schedule", {}).get("times", ["16:30", "20:30"])
    # --catchup: משימת ההשלמה (בכל התחברות ל-Windows / התעוררות). אף פעם לא מרדימה את המחשב.
    CATCHUP = "--catchup" in sys.argv
    lock = take_lock()
    if not lock:
        if not CATCHUP: log.info("עותק אחר של הבוט כבר רץ – יוצא")
        return
    if CATCHUP:
        from bot import is_shabbat
        if done_today() or is_shabbat(config) or not should_post(times, config.get("schedule", {}).get("friday_time", "12:30")):
            return   # אין מה להשלים – יוצאים בשקט, בלי לכתוב ללוג
    woke_for_us = TEST or (not CATCHUP and idle_seconds() > IDLE_AT_START_SEC)
    if "--no-sleep" in sys.argv: woke_for_us = False   # בדיקה כשאתה ליד המחשב
    slot = current_slot_index(times)
    log.info(f"התחלה {'[בדיקת שינה] ' if TEST else ''}{'[השלמה אחרי הדלקה/התעוררות] ' if CATCHUP else ''}"
             f"| שעה {times[slot]} | מחשב היה ריק: {woke_for_us}")

    if not TEST:   # היו ימים בלי פוסט? בודקים ביומן של Windows למה ושולחים הסבר ל-Discord (פעם אחת)
        try:
            import missed, report
            missed.check_and_report(config, report.send_discord)
        except Exception as e:
            log.info(f"בדיקת ריצות שהתפספסו נכשלה: {e}")

    NOW = "--now" in sys.argv   # run_now.bat: לפרסם עכשיו בלי לחכות לשעה
    go = TEST or NOW or should_post(times, config.get("schedule", {}).get("friday_time", "12:30"))
    if go and not (TEST or NOW) and tries_today() >= MAX_TRIES_PER_DAY:
        log.info(f"כבר {MAX_TRIES_PER_DAY} ניסיונות היום – לא מנסה שוב עד מחר")
        go = False
    if go:
        if not (TEST or NOW): tries_today(add=True)
        if not wait_for_internet():
            log.info("אין אינטרנט גם אחרי 3 דקות – מנסה בכל זאת")
        try:
            run_post_safe()
            log.info("סיום פרסום")
        except Exception as e:
            log.info(f"שגיאה: {e}")
    else:
        log.info("כבר פורסם היום / עוד לא הגיעה השעה של היום – לא מפרסם")

    if not TEST and ran_today():
        # "פרסמתי היום" ל-healthchecks.io (רק אם הוגדר HEALTHCHECK_URL ב-.env).
        # אם האות לא מגיע בזמן (מחשב כבוי / לא רץ) – האתר שולח התראה ל-Discord.
        import report
        report.ping_healthcheck(today_summary())

    if not TEST:   # תזכורות: "פנה אליך מישהו השבוע?" + מתי להחליף טקסטים/תמונה (CONTENT_PLAN.md)
        try:
            import reminders, report
            reminders.send_due(config, report.send_discord)
        except Exception as e:
            log.info(f"תזכורות נכשלו: {e}")

    if not TEST:   # שיעור האנגלית היומי בטלגרם
        try:
            send_english_lesson(woke_for_us)
        except Exception as e:
            log.info(f"שיעור אנגלית נכשל: {e}")

    import bot
    if bot.CHROME_DIED:
        log.info("Chrome נפל באמצע הריצה – לא מרדים את המחשב")
        woke_for_us = False

    if woke_for_us and sys.platform == "win32":
        idle = idle_seconds()
        if idle > (90 if TEST else IDLE_AT_END_SEC):
            log.info("מחזיר את המחשב לשינה")
            time.sleep(5)
            go_to_sleep()
        else:
            log.info(f"מישהו משתמש במחשב (לפני {idle:.0f} שניות) – לא מכבה")

if __name__ == "__main__":
    main()
