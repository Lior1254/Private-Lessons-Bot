# ===================================================
# bot.py – הבוט עצמו
# מפרסם לכל הקבוצות דרך Chrome, בודק שכל פוסט עלה ומדווח ל-Discord.
# הרצה ידנית: python bot.py   (או run_once.bat / test_live.bat)
# הרצה אוטומטית: scheduled_run.py דרך מתזמן המשימות של Windows
# ===================================================
import os, re, json, random, logging, time
import pyperclip, ctypes, sys
from selenium.webdriver.common.keys import Keys
from datetime import datetime, time as dtime
from dotenv import load_dotenv
from selenium import webdriver
from selenium.webdriver.common.by import By

from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.chrome.options import Options
from selenium.common.exceptions import TimeoutException
from webdriver_manager.chrome import ChromeDriverManager
from selenium.webdriver.chrome.service import Service

load_dotenv()
import report
LAST_REASON = ""
os.makedirs("logs", exist_ok=True)
logging.basicConfig(filename="logs/history.log", level=logging.INFO,
                    format="%(asctime)s - %(message)s", encoding="utf-8")

def load_config():
    with open("config.json", "r", encoding="utf-8") as f:
        return json.load(f)

def is_shabbat(config):
    now = datetime.now()
    weekday = now.weekday()
    friday_cutoff = dtime(*map(int, config["shabbat"]["friday_cutoff"].split(":")))
    saturday_end  = dtime(*map(int, config["shabbat"]["saturday_end"].split(":")))
    if weekday == 4 and now.time() >= friday_cutoff: return True
    if weekday == 5 and now.time() < saturday_end:   return True
    return False

def is_posting_hours(config):
    now = datetime.now().time()
    return dtime(config["post_hours"]["start"], 0) <= now <= dtime(config["post_hours"]["end"], 0)

def current_content(config, today=None):
    """איזה סט טקסטים ותמונות מפרסמים היום – לפי content_plan ב-config.json (ראה CONTENT_PLAN.md).
    כל שלב תקף מתאריך from ועד השלב הבא. תיקיות יחסיות ל-posts/."""
    today = (today or datetime.now().date()).isoformat()
    cur = {"name": "old", "texts": "texts", "images": "images"}
    for p in sorted(config.get("content_plan", []), key=lambda p: p["from"]):
        if p["from"] <= today: cur = p
    return cur

def text_path(name):
    """טקסט מהסט הישן נשמר בשם בלבד (post3.txt), מסטים אחרים עם התיקייה (texts_b/b1.txt)."""
    return os.path.join("posts", name) if "/" in name else os.path.join("posts/texts", name)

def get_texts_for_groups(n, content=None):
    """מחזיר n טקסטים – כל קבוצה מקבלת טקסט אחר (בלי חזרות עד שנגמרים)."""
    content = content or {"texts": "texts"}
    folder = content["texts"]
    files = [f if folder == "texts" else f"{folder}/{f}"
             for f in sorted(os.listdir(os.path.join("posts", folder)))
             if f.endswith(".txt") and f not in content.get("skip", [])]
    files += [x for x in content.get("extra", []) if os.path.exists(text_path(x))]
    picked = []
    while len(picked) < n:
        batch = files[:]
        random.shuffle(batch)
        picked.extend(batch)
    result = []
    for name in picked[:n]:
        with open(text_path(name), "r", encoding="utf-8") as f:
            result.append((f.read().strip(), name))
    return result

def avoid_repeats(groups, texts, last_posts):
    """שאף קבוצה לא תקבל את אותו טקסט כמו בפוסט הקודם שלה – מחליפים טקסט עם קבוצה אחרת."""
    last = lambda g: (last_posts.get(g["id"]) or {}).get("text")
    for i, g in enumerate(groups):
        if texts[i][1] != last(g): continue
        for j, other in enumerate(groups):
            if j != i and texts[j][1] != last(g) and texts[i][1] != last(other):
                texts[i], texts[j] = texts[j], texts[i]
                break

STATE_FILE = "logs/last_posted.json"

def load_state():
    try:
        with open(STATE_FILE, "r", encoding="utf-8") as f: return json.load(f)
    except Exception: return {}

def save_state(state):
    with open(STATE_FILE, "w", encoding="utf-8") as f: json.dump(state, f, ensure_ascii=False, indent=1)

def get_image_path(content=None, today=None):
    """תמונה אחת לכל הריצה. כשיש כמה תמונות בתיקייה – מתחלפות כל יומיים (כחול, כחול, מנטה, מנטה...),
    כך שכל תמונה מקבלת גם את 16:30 וגם את 20:30 (השעה מתחלפת כל יום) ואפשר להשוות ביניהן."""
    folder = os.path.join("posts", (content or {}).get("images", "images"))
    images = sorted(f for f in os.listdir(folder) if f.lower().endswith((".jpg", ".jpeg", ".png")))
    day = (today or datetime.now().date()).toordinal()
    return os.path.abspath(os.path.join(folder, images[(day // 2) % len(images)]))

RUN_DONE_FILE = "logs/run_done.json"

def mark_run_done(run_id):
    """הריצה של היום הגיעה עד הסוף. scheduled_run --catchup בודק את זה כשהמחשב נדלק/מתעורר."""
    with open(RUN_DONE_FILE, "w", encoding="utf-8") as f:
        json.dump({"date": datetime.now().strftime("%Y-%m-%d"), "run": run_id,
                   "time": datetime.now().isoformat(timespec="seconds")}, f)

CONTENT_LOG = "logs/content_log.csv"

def log_content(run_id, mode, content, image_path):
    """איזה סט ואיזו תמונה היו בכל ריצה – כדי להשוות מול מי שפנה (logs/leads.csv)."""
    new = not os.path.exists(CONTENT_LOG)
    with open(CONTENT_LOG, "a", encoding="utf-8-sig") as f:
        if new: f.write("time,run,mode,set,image\n")
        f.write(f"{datetime.now():%Y-%m-%d %H:%M},{run_id},{mode},{content.get('name','')},{os.path.basename(image_path)}\n")

def type_into(driver, element, text):
    """כותב טקסט ישירות לתוך Chrome – בלי לוח ההעתקה.
    עובד גם כשהמחשב נעול בסיסמה (אז Windows חוסם את הלוח)."""
    lines = text.split("\n")
    for i, line in enumerate(lines):
        if line:
            driver.execute_cdp_cmd("Input.insertText", {"text": line})
        if i < len(lines) - 1:
            element.send_keys(Keys.SHIFT, Keys.ENTER)   # ירידת שורה בתוך הפוסט
        time.sleep(0.05)

def paste_into(element, text):
    """כותב לשדה. קודם בלי לוח ההעתקה; אם זה לא נקלט – דרך הלוח (ומחזיר את מה שהיה בו)."""
    driver = element.parent
    first = next((l for l in text.split("\n") if l.strip()), "")[:12]
    try:
        type_into(driver, element, text)
        time.sleep(0.3)
        written = driver.execute_script("return arguments[0].value || arguments[0].innerText || ''", element)
        if first and first in written.replace("\u00a0", " "):
            return
        logging.info("הכתיבה הישירה לא נקלטה – מנסה דרך הלוח")
    except Exception as e:
        logging.info(f"כתיבה ישירה נכשלה ({e}) – מנסה דרך הלוח")
    try:   # מנקים מה שאולי נכתב חלקית, כדי שלא יהיה כפול
        element.send_keys(Keys.CONTROL, 'a'); element.send_keys(Keys.DELETE)
    except Exception: pass
    try: old = pyperclip.paste()
    except Exception: old = None
    pyperclip.copy(text)
    element.send_keys(Keys.CONTROL, 'v')
    time.sleep(0.3)
    if old is not None:
        try: pyperclip.copy(old)
        except Exception: pass

def keep_awake(on=True):
    """מונע מ-Windows להירדם באמצע הפרסום."""
    if sys.platform != "win32": return
    ES_CONTINUOUS, ES_SYSTEM_REQUIRED = 0x80000000, 0x00000001
    flags = ES_CONTINUOUS | (ES_SYSTEM_REQUIRED if on else 0)
    try: ctypes.windll.kernel32.SetThreadExecutionState(flags)
    except Exception: pass

COOKIES_FILE = "fb_cookies.json"

def offscreen_x():
    """נקודה מימין לקצה של כל המסכים יחד."""
    try:
        um = ctypes.windll.user32
        return um.GetSystemMetrics(76) + um.GetSystemMetrics(78) + 50  # SM_XVIRTUALSCREEN + SM_CXVIRTUALSCREEN
    except Exception:
        return 4000

def debug_snapshot(driver, label):
    """כשמשהו נכשל – שומר צילום מסך ומצב הדף ב-logs, כדי שנדע למה."""
    try:
        name = f"logs/fail_{datetime.now():%m%d_%H%M%S}_{label}.png"
        driver.save_screenshot(name)
        info = driver.execute_script(
            "return [document.visibilityState, document.title, location.href, window.innerWidth+'x'+window.innerHeight]")
        logging.info(f"כישלון ({label}): {info} | צילום: {name}")
    except Exception as e:
        logging.info(f"כישלון ({label}), לא הצלחתי לצלם: {e}")

def create_driver():
    options = Options()
    if os.environ.get("BOT_SHOW"):
        # הרצה ידנית – רואים את הכל בלייב
        options.add_argument("--start-maximized")
    else:
        # חלון מימין לכל המסכים – לא קופץ מעל העבודה שלך ולא לוקח את העכבר
        # (לא -32000: זה המיקום של חלון ממוזער, ואז פייסבוק לא מצייר את הדף)
        options.add_argument(f"--window-position={offscreen_x()},0")
        options.add_argument("--window-size=1280,900")
    # שהדף ימשיך לעבוד גם כשהחלון לא נראה
    options.add_argument("--disable-backgrounding-occluded-windows")
    options.add_argument("--disable-renderer-backgrounding")
    options.add_argument("--disable-background-timer-throttling")
    options.add_argument("--disable-notifications")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-blink-features=AutomationControlled")
    options.add_experimental_option("excludeSwitches", ["enable-automation"])
    options.add_experimental_option("useAutomationExtension", False)
    return webdriver.Chrome(service=Service(ChromeDriverManager().install()), options=options)

def save_cookies(driver):
    with open(COOKIES_FILE, "w") as f: json.dump(driver.get_cookies(), f)

def load_cookies(driver):
    if not os.path.exists(COOKIES_FILE): return False
    driver.get("https://www.facebook.com")
    time.sleep(1)
    with open(COOKIES_FILE, "r") as f: cookies = json.load(f)
    for c in cookies:
        try: driver.add_cookie(c)
        except: pass
    driver.refresh()
    time.sleep(2)
    return True

class LoggedOut(RuntimeError):
    """פייסבוק לא מכיר את החיבור השמור. הטקסט = למה (באנגלית, נשלח ל-Discord)."""

def logged_out_error(driver):
    """בודק למה החיבור לפייסבוק לא עובד ומחזיר LoggedOut עם הסבר ברור."""
    url = ""
    try: url = driver.current_url
    except Exception: pass
    debug_snapshot(driver, "logged_out")
    now = datetime.now()
    if not os.path.exists(COOKIES_FILE):
        return LoggedOut("There is no saved Facebook login (fb_cookies.json is missing).")
    saved = datetime.fromtimestamp(os.path.getmtime(COOKIES_FILE))
    age = f"saved on {saved:%d/%m/%Y}, {(now - saved).days} days ago"
    expires = None
    try:
        with open(COOKIES_FILE) as f:
            exp = [c["expiry"] for c in json.load(f) if c.get("name") in ("c_user", "xs") and c.get("expiry")]
        if exp: expires = datetime.fromtimestamp(min(exp))
    except Exception: pass
    if "checkpoint" in url or "two_step" in url or "two_factor" in url:
        return LoggedOut(f"Facebook is asking for a security check (it wants to confirm it's you). Login {age}.")
    if expires and expires < now:
        return LoggedOut(f"The saved login expired on {expires:%d/%m/%Y} (login {age}).")
    return LoggedOut(f"Facebook cancelled the saved login before its expiry date"
                     f"{f' ({expires:%d/%m/%Y})' if expires else ''}. Login {age}. "
                     f"Usual causes: Facebook ends sessions that look unused, a password change, "
                     f"or 'Log out of all devices'.")

def explain_error(e):
    """שגיאה → (מה קרה, למה, איך מתקנים) – להודעת Discord."""
    msg = str(e).split("\n")[0][:250]
    low = f"{type(e).__name__} {e}".lower()
    login_fix = ("Double-click **test_live.bat**, log in to Facebook in Chrome, "
                 "then press Enter in the black window.")
    if isinstance(e, LoggedOut):
        return "🔑 Facebook login is not valid", msg, login_fix
    if isinstance(e, EOFError):
        return ("⌨️ The bot needed a Facebook login, but nobody could type",
                "The saved login didn't work, and the bot was started without a window "
                "to press Enter in (for example from Claude Code).", login_fix)
    if "session not created" in low or "only supports chrome version" in low or "cannot find chrome" in low:
        return ("🌐 Chrome could not start", f"`{msg}`",
                "Update Chrome (open chrome://settings/help), restart the PC, then run **test_live.bat**.")
    if any(k in low for k in ("err_internet_disconnected", "err_name_not_resolved", "max retries exceeded",
                              "getaddrinfo", "connectionerror", "err_connection")):
        return ("📡 No internet", f"`{msg}`",
                "Check the PC's Wi-Fi or cable. The next scheduled run tries again, or double-click **run_now.bat**.")
    return (f"❓ Unexpected error ({type(e).__name__})", f"`{msg}`",
            "Look at logs/history.log and the newest logs/fail_*.png. "
            "If it happens again, show the error to Claude.")

def is_logged_in(driver):
    """מחובר לפייסבוק רק אם יש cookie בשם c_user (הכתובת לבד לא מספיקה)."""
    try: return driver.get_cookie("c_user") is not None and "login" not in driver.current_url
    except Exception: return False

def ensure_logged_in(driver):
    if load_cookies(driver) and is_logged_in(driver):
        return
    if os.environ.get("BOT_SCHEDULED"):
        # ריצה אוטומטית – אין מי שיתחבר, לא מחכים לנצח
        raise logged_out_error(driver)
    driver.set_window_position(0, 0)   # מחזירים את החלון למסך כדי שתוכל להתחבר
    driver.maximize_window()
    driver.get("https://www.facebook.com")
    print("\n  [!] התחבר ידנית בחלון שנפתח ולחץ Enter")
    input("  Enter: ")
    while not is_logged_in(driver):   # לא שומרים חיבור ריק אם לחצו Enter מוקדם מדי
        print("  [!] עדיין לא מחובר לפייסבוק – סיים להתחבר ב-Chrome ולחץ Enter שוב")
        input("  Enter: ")
    save_cookies(driver)
    if not os.environ.get("BOT_SHOW"):
        driver.set_window_position(-32000, -32000)

def strip_links(text):
    """לקבוצות שאוסרות קישורים חיצוניים: wa.me/972... (050-...) → רק מספר הטלפון."""
    text = re.sub(r"wa\.me/\d+\s*\((0[\d-]+)\)", r"\1", text)
    text = re.sub(r"\bwa\.me/972(\d{2})(\d{7})\b", r"0\1-\2", text)   # קישור בלי מספר בסוגריים → מספר
    text = re.sub(r"https?://\S+|\bwa\.me/\S+", "", text)
    return text

JOIN_TEXTS = ["הצטרפות לקבוצה", "הצטרף לקבוצה", "הצטרפות", "Join group", "Join Group"]
PENDING_JOIN_TEXTS = ["ביטול הבקשה", "ביטול בקשה", "Cancel request", "Cancel Request"]

def membership(driver):
    """member / requested (ממתין לאישור הצטרפות) / not_member – לפי הכפתורים בראש הקבוצה."""
    try:
        texts = driver.execute_script(
            "return [...document.querySelectorAll('div[role=button], a[role=button]')].slice(0,60)"
            ".map(b => (b.innerText||'').trim()).filter(t => t && t.length < 40)")
    except Exception:
        return "member"
    if any(t in PENDING_JOIN_TEXTS for t in texts): return "requested"
    if any(t in JOIN_TEXTS for t in texts): return "not_member"
    return "member"

# ========== פרסום – כתיבה דרך מקלדת ==========
def post_to_group(driver, group_id, message, image_path, title=""):
    global LAST_REASON
    LAST_REASON = ""
    driver.get(f"https://www.facebook.com/groups/{group_id}")
    time.sleep(1.5)

    if membership(driver) != "member":
        LAST_REASON = "NOT_MEMBER"
        return False

    button_clicked = False
    for xpath in [
        "//span[text()='יצירת פוסט']",
        "//span[text()='כתיבת פוסט']",
        "//span[text()='צור פוסט']",
        "//span[text()='Create post']",
        "//span[text()='Write something']",
        "//div[@role='button'][contains(.,'יצירת פוסט')]",
        "//div[@role='button'][contains(.,'כתיבת פוסט')]",
        "//div[@role='button'][contains(.,'צור פוסט')]",
        "//div[@role='button'][contains(.,'כאן כותבים')]",
        "//div[@role='button'][contains(.,'Write something')]",
    ]:
        try:
            WebDriverWait(driver, 1.5).until(EC.element_to_be_clickable((By.XPATH, xpath))).click()
            time.sleep(0.5)
            button_clicked = True
            break
        except TimeoutException: continue

    if not button_clicked:
        # fallback: לחץ ישירות על תיבת הטקסט (פוסט מהיר ללא כפתור)
        for xp in [
            "//*[@aria-placeholder='כאן כותבים...']",
            "//*[@aria-placeholder='Write something...']",
            "//div[@role='dialog']//div[@contenteditable='true']",
            "//div[contains(@aria-placeholder,'כאן')]",
            "//div[contains(@aria-placeholder,'Write')]",
        ]:
            try:
                WebDriverWait(driver, 3).until(EC.element_to_be_clickable((By.XPATH, xp))).click()
                time.sleep(1)
                button_clicked = True
                break
            except TimeoutException: continue

    if not button_clicked:
        buttons = driver.find_elements(By.XPATH, "//div[@role='button'] | //span[@role='button']")
        texts = [b.text.strip() for b in buttons if b.text.strip()][:15]
        print(f"    [!] כפתור יצירת פוסט לא נמצא. כפתורים בדף: {texts}")
        logging.info(f"כפתור יצירת פוסט לא נמצא בקבוצה {group_id}. כפתורים: {texts}")
        debug_snapshot(driver, "no_button")
        LAST_REASON = "\"Write post\" button not found"
        return False

    try:
        WebDriverWait(driver, 6).until(EC.presence_of_element_located((By.XPATH, "//div[@role='dialog']")))
    except TimeoutException:
        print("    [!] דיאלוג פרסום לא נפתח")
        debug_snapshot(driver, "no_dialog")
        LAST_REASON = "Post dialog did not open"
        return False
    time.sleep(1)

    if title:
        title_written = False
        combined_xpath = (
            "//input[@placeholder='הוספת כותרת']"
            " | //input[@placeholder='Add a title']"
            " | //div[@role='dialog']//input[contains(@placeholder,'כותרת')]"
            " | //div[@role='dialog']//input[contains(@placeholder,'itle')]"
            " | //div[@role='dialog']//*[@aria-label='הוספת כותרת']"
            " | //div[@role='dialog']//*[@aria-placeholder='הוספת כותרת']"
            " | //div[@role='dialog']//*[@data-placeholder='הוספת כותרת']"
            " | //div[@role='dialog']//*[@aria-label='Add a title']"
            " | //div[@role='dialog']//*[@aria-placeholder='Add a title']"
            " | //div[@role='dialog']//*[contains(@aria-placeholder,'יצירת פוסט')]"
            " | //div[@role='dialog']//*[contains(@data-placeholder,'יצירת פוסט')]"
            " | //div[@role='dialog']//*[contains(@placeholder,'יצירת פוסט')]"
        )
        try:
            title_field = WebDriverWait(driver, 5).until(
                EC.element_to_be_clickable((By.XPATH, combined_xpath))
            )
            driver.execute_script("arguments[0].focus(); arguments[0].click();", title_field)
            time.sleep(0.2)
            paste_into(title_field, title)
            title_written = True
        except TimeoutException:
            pass
        if not title_written:
            # אין שדה כותרת – שמים את הכותרת בשורה הראשונה של הטקסט
            # (בעבר זה הודבק עם Ctrl+V לחלון הפתוח – מסוכן כשעובדים על המחשב)
            message = title + "\n\n" + message

    for xp in ["//*[@aria-placeholder='כאן כותבים...']",
               "//*[@aria-placeholder='Write something...']",
               "//div[@role='dialog']//div[@contenteditable='true']"]:
        try:
            box = WebDriverWait(driver, 2).until(EC.presence_of_element_located((By.XPATH, xp)))
            driver.execute_script("arguments[0].focus(); arguments[0].click();", box)
            time.sleep(0.2)
            paste_into(box, message)
            break
        except TimeoutException: continue

    win_path = os.path.abspath(image_path).replace("/", "\\")
    try:
        inputs = driver.find_elements(By.XPATH, "//div[@role='dialog']//input[@type='file']")
        if not inputs: inputs = driver.find_elements(By.XPATH, "//input[@type='file']")
        for inp in inputs:
            try:
                driver.execute_script("arguments[0].style.display='block';", inp)
                inp.send_keys(win_path)
                time.sleep(0.5)
                break
            except: continue
    except Exception as e:
        print(f"    [!] שגיאת תמונה: {e}")

    time.sleep(0.3)

    for xp in ["//div[@role='dialog']//div[@role='button'][.//span[text()='פרסום']]",
               "//div[@role='dialog']//div[@role='button'][.//span[text()='פרסם']]",
               "//div[@role='dialog']//div[@role='button'][.//span[text()='Post']]",
               "//div[@role='dialog']//div[@aria-label='פרסום']"]:
        try:
            WebDriverWait(driver, 2).until(EC.element_to_be_clickable((By.XPATH, xp))).click()
        except TimeoutException: continue
        # מחכים שהפוסט באמת יעלה (התמונה צריכה זמן) – עד שחלון הפרסום נסגר
        try:
            WebDriverWait(driver, 60).until_not(
                EC.presence_of_element_located((By.XPATH, "//div[@role='dialog']//div[@role='button'][.//span[text()='פרסום' or text()='פרסם' or text()='Post']]")))
        except TimeoutException:
            print("    [!] חלון הפרסום לא נסגר אחרי 60 שניות", end=" ")
            debug_snapshot(driver, "not_published")
            LAST_REASON = "Clicked Post but it did not go through in 60s"
            return False
        time.sleep(random.uniform(10, 15))
        return True

    debug_snapshot(driver, "no_publish_button")
    LAST_REASON = "\"Post\" button not found"
    return False


PENDING_FILE = "logs/pending.json"
PENDING_MAX_DAYS = 7      # פוסט שממתין לאישור יותר משבוע – מפרסמים שוב
CHROME_DIED = False       # scheduled_run בודק את זה: אם Chrome נפל לא מרדימים את המחשב

class ChromeDied(Exception):
    pass

def chrome_dead(e):
    """שגיאות שאומרות שהחיבור ל-Chrome נעלם (המחשב נרדם / Chrome קרס)."""
    msg = str(e).lower()
    return any(k in msg for k in ("invalid session id", "not connected to devtools", "disconnected",
                                  "no such window", "target window already closed",
                                  "max retries exceeded", "connection refused", "chrome not reachable"))

LAST_POST_FILE = "logs/last_post.json"
SURVIVAL_CSV = "logs/survival.csv"

def load_json(path):
    try:
        with open(path, "r", encoding="utf-8") as f: return json.load(f)
    except Exception: return {}

def save_json(path, data):
    with open(path, "w", encoding="utf-8") as f: json.dump(data, f, ensure_ascii=False, indent=1)

def load_pending():
    try:
        with open(PENDING_FILE, "r", encoding="utf-8") as f: return json.load(f)
    except Exception: return {}

def save_pending(p):
    with open(PENDING_FILE, "w", encoding="utf-8") as f: json.dump(p, f, ensure_ascii=False, indent=1)

def run_post():
    config = load_config()
    now_str = datetime.now().strftime('%d/%m/%Y %H:%M')

    if config.get("test_mode"):
        mode = "[TEST]"
    elif os.environ.get("BOT_DEMO"):
        mode = "[DEMO]"   # קבוצות הדמו של ליאור – מותר גם בשבת ומחוץ לשעות (ליאור אישר 26/12)
    else:
        if is_shabbat(config):
            print(f"[{now_str}] שבת שלום!"); return
        if not is_posting_hours(config):
            print(f"[{now_str}] מחוץ לשעות"); return
        mode = ""

    sched = config.get("schedule", {})
    min_gap = sched.get("min_minutes_between_groups", 3)
    max_gap = sched.get("max_minutes_between_groups", 8)
    min_hours = sched.get("min_hours_between_posts_same_group", 20)

    state = load_state()
    groups = []
    if os.environ.get("BOT_DEMO"):
        # בדיקה: רק קבוצות הדמו, המתנה קצרה, בלי לגעת בקבוצות האמיתיות
        demo = [g for g in config.get("_groups_disabled", []) if "דמו" in g["name"]]
        min_gap = max_gap = 0.2
        mode = "[DEMO]"
        state = {}
    for g in (demo if os.environ.get("BOT_DEMO") else config["groups"]):
        last = state.get(g["id"])
        if last and not config.get("test_mode"):
            hours = (datetime.now() - datetime.fromisoformat(last)).total_seconds() / 3600
            # every_days=1 → 14 שעות (מ-20:30 אתמול ל-16:30 היום יש רק 20 שעות, ולפני כן זה דילג על הקבוצות)
            if hours < max(min_hours, g.get("every_days", 1) * 24 - 10):
                print(f"  דילוג על '{g['name']}' – פורסם לפני {hours:.0f} שעות")
                continue
        groups.append(g)
    if not groups:
        print(f"[{now_str}] אין קבוצות לפרסם כרגע")
        if not os.environ.get("BOT_DEMO"): mark_run_done("no groups left")
        return
    random.shuffle(groups)  # סדר אחר בכל פעם – נראה פחות כמו בוט

    content = current_content(config)
    texts = get_texts_for_groups(len(groups), content)
    image_path = get_image_path(content)
    content_line = (f"🖼 Post set: **{content.get('name', 'old')}** · image: "
                    f"**{os.path.splitext(os.path.basename(image_path))[0]}**")
    title = config.get("post_title", "")
    total = len(groups)
    print(f"\n[{now_str}] {mode} מתחיל – {total} קבוצות, {min_gap}-{max_gap} דקות בין קבוצה לקבוצה")

    started = datetime.now()
    run_mode = "demo" if os.environ.get("BOT_DEMO") else "real"
    results = []
    run_id = started.strftime("%Y%m%d_%H%M%S")
    pending = load_pending() if run_mode == "real" else {}
    last_posts = load_json(LAST_POST_FILE) if run_mode == "real" else {}
    avoid_repeats(groups, texts, last_posts)
    log_content(run_id, run_mode, content, image_path)
    survival = []      # האם הפוסט הקודם בכל קבוצה עדיין שם
    measured = {}      # ספירה אחרי פרסום, לכל קבוצה
    global CHROME_DIED
    CHROME_DIED = False
    keep_awake(True)
    driver = create_driver()
    try:
        ensure_logged_in(driver)

        def attempt(group, message, text_file):
            """מפרסם לקבוצה אחת ובודק בדף 'התוכן שלי' של הקבוצה שהפוסט באמת שם."""
            gid = group["id"]
            snippet = report.snippet_of(message)
            before = report.content_counts(driver, gid, snippet)
            try:
                ok = post_to_group(driver, gid, message, image_path, title)
                reason = LAST_REASON
            except Exception as e:
                if chrome_dead(e): raise ChromeDied(str(e).split("\n")[0][:200])
                ok, reason = False, f"Error: {str(e)[:80]}"
            if not ok and reason == "NOT_MEMBER":
                return "notmember", ""
            if not ok:
                if not is_logged_in(driver):
                    raise logged_out_error(driver)
                return "failed", reason
            time.sleep(5)
            after = report.content_counts(driver, gid, snippet)
            measured[gid] = after
            logging.info(f"אימות '{group['name']}': לפני {before} אחרי {after}")
            return report.decide_status(before, after), ""

        def still_waiting(group):
            """יש פוסט קודם שעדיין ממתין לאישור, ועוד לא עבר שבוע? אז לא שולחים עוד אחד."""
            p = pending.get(group["id"])
            if not p: return False
            days = (datetime.now() - datetime.fromisoformat(p["since"])).total_seconds() / 86400
            if days >= PENDING_MAX_DAYS:
                pending.pop(group["id"]); save_pending(pending)
                return False
            try:
                with open(text_path(p["text"]), encoding="utf-8") as f:
                    snippet = report.snippet_of(f.read())
                n = report._count_on(driver, f"https://www.facebook.com/groups/{group['id']}/my_pending_content", snippet)
            except Exception as e:
                if chrome_dead(e): raise ChromeDied(str(e).split("\n")[0][:200])
                n = 0
            if n > 0:
                return True
            pending.pop(group["id"]); save_pending(pending)   # אושר או נדחה – אפשר לפרסם
            return False

        def check_previous(group):
            """הפוסט הקודם שפרסמנו בקבוצה (✅) – עדיין שם, או שנמחק?"""
            rec = last_posts.get(group["id"])
            if not rec: return
            try:
                with open(text_path(rec["text"]), encoding="utf-8") as f:
                    snippet = report.snippet_of(f.read())
                n = report._count_on(driver, f"https://www.facebook.com/groups/{group['id']}/my_posted_content", snippet)
            except Exception as e:
                if chrome_dead(e): raise ChromeDied(str(e).split("\n")[0][:200])
                return
            if n < 0: return
            kept = n >= rec["posted"]
            survival.append({"id": group["id"], "name": group["name"], "kept": kept, "since": rec["time"][:10]})
            logging.info(f"פוסט קודם ב-'{group['name']}' ({rec['time'][:10]}): {'עדיין שם' if kept else 'נמחק'} ({n}/{rec['posted']})")

        for i, group in enumerate(groups):
            message, text_file = texts[i]
            if group.get("no_links"):
                message = strip_links(message)
            remaining = total - i - 1
            print(f"  [{i+1}/{total}] {group['name']}...", end=" ", flush=True)
            try:
                if run_mode == "real": check_previous(group)
                if still_waiting(group):
                    since = pending[group["id"]]["since"][:10]
                    results.append({"id": group["id"], "name": group["name"], "text": "",
                                    "status": "waiting", "reason": f"post from {since} still waiting", "attempts": 1})
                    report.save_results([results[-1]], run_id, run_mode)
                    print(f"⏸ עדיין ממתין לאישור מ-{since} – דילוג")
                    continue
                status, reason = attempt(group, message, text_file)
            except ChromeDied: raise
            except RuntimeError: raise
            except Exception as e:
                if chrome_dead(e): raise ChromeDied(str(e).split("\n")[0][:200])
                raise
            if run_mode == "real":
                if status == "pending":
                    pending[group["id"]] = {"since": datetime.now().isoformat(timespec="seconds"), "text": text_file}
                    save_pending(pending)
                elif status == "published":
                    pending.pop(group["id"], None); save_pending(pending)
                if status == "published" and group["id"] in measured:
                    last_posts[group["id"]] = {"text": text_file, "posted": measured[group["id"]]["posted"],
                                               "time": datetime.now().isoformat(timespec="seconds")}
                    save_json(LAST_POST_FILE, last_posts)
            results.append({"id": group["id"], "name": group["name"], "text": text_file,
                            "status": status, "reason": reason, "attempts": 1,
                            "_message": message})
            report.save_results([results[-1]], run_id, run_mode)   # נשמר מיד
            print(f"{report.ICONS[status]} {report.NAMES[status]} {reason}")
            logging.info(f"{report.NAMES[status]} – '{group['name']}' | {text_file} {reason}")
            if status != "failed" and run_mode == "real":
                state[group["id"]] = datetime.now().isoformat(timespec="seconds")
                save_state(state)
            if remaining > 0 and status != "notmember":
                wait = random.uniform(min_gap, max_gap) * 60
                print(f"    ממתין {wait/60:.1f} דקות...")
                time.sleep(wait)

        # ניסיון חוזר אחד בסוף – רק לקבוצות שנכשלו, ורק אם לא הכל נכשל
        notes = []
        failed = [r for r in results if r["status"] == "failed"]
        if failed and len(failed) == len(results):
            notes.append("❗ Every group failed – probably a general problem (Facebook login or a site change). "
                         "No retry. Screenshots are in the logs folder.")
        elif failed:
            print(f"\n  ניסיון חוזר ל-{len(failed)} קבוצות...")
            time.sleep(min_gap * 60)
            for r in failed:
                status, reason = attempt({"id": r["id"], "name": r["name"]}, r["_message"], r["text"])
                r.update(status=status, reason=reason or r["reason"], attempts=2)
                report.save_results([r], run_id, run_mode)
                logging.info(f"ניסיון חוזר: {report.NAMES[status]} – '{r['name']}' {reason}")
                if status != "failed" and run_mode == "real":
                    state[r["id"]] = datetime.now().isoformat(timespec="seconds")
                    save_state(state)

        report.save_survival(survival, SURVIVAL_CSV)
        text = report.build_report(results, started, run_mode, notes, survival, content_line)
        print("\n" + text)
        report.send_discord(text)
        if run_mode == "real": mark_run_done(run_id)   # רק ריצה שהגיעה עד הסוף נחשבת "גמורה"
        return results
    except ChromeDied as e:
        # Chrome נעלם באמצע (המחשב נרדם / Chrome קרס): עוצרים, מדווחים, ולא ממשיכים מחר בשעה אקראית
        CHROME_DIED = True
        done = {r["id"] for r in results}
        not_done = [g["name"] for g in groups if g["id"] not in done]
        logging.info(f"Chrome נפל באמצע הריצה: {e}")
        note = (f"💥 **Chrome closed in the middle of the run** at {datetime.now():%H:%M} "
                f"(after {len(results)}/{len(groups)} groups). Probably the PC went to sleep or Chrome crashed.\n"
                f"Stopped – no retry. The PC was left awake.\n"
                f"Not posted: {', '.join(not_done) if not_done else '-'}\n"
                f"Error: `{str(e)[:150]}`")
        report.save_survival(survival, SURVIVAL_CSV)
        text = report.build_report(results, started, run_mode, [note], survival) if results else \
               f"🤖 **Run** · {started:%a %d/%m/%Y · %H:%M}\n" + note
        print("\n" + text)
        report.send_discord(text)
        return results
    except KeyboardInterrupt: raise
    finally:
        keep_awake(False)
        try:   # מרעננים את ה-cookies בכל ריצה, כדי שההתחברות לפייסבוק לא תפוג
            if is_logged_in(driver): save_cookies(driver)
        except Exception: pass
        try:
            time.sleep(2)
            driver.quit()
        except: pass

def run_post_safe():
    for attempt in range(1, 3):
        try:
            run_post(); return
        except KeyboardInterrupt: raise
        except Exception as e:
            print(f"  [!] ניסיון {attempt}/2 נכשל: {e}")
            logging.info(f"הריצה נכשלה ({attempt}/2): {e}")
            # בעיית התחברות לא תיפתר מעצמה תוך דקה – לא מנסים שוב
            if attempt < 2 and not isinstance(e, (LoggedOut, EOFError)):
                time.sleep(60)
            else:
                what, why, fix = explain_error(e)
                report.send_discord(f"❌ **Run {datetime.now():%a %d/%m/%Y · %H:%M} stopped**\n"
                                    f"**What happened:** {what}\n"
                                    f"**Why:** {why}\n"
                                    f"**How to fix:** {fix}\n"
                                    f"Groups posted before the stop are saved in logs/results.csv.")
                return

def is_todays_slot(slot_index, slots_count):
    """פוסט אחד ביום – כל יום משתמשים בשעה אחרת מהרשימה (מתחלף)."""
    return datetime.now().date().toordinal() % slots_count == slot_index

if __name__ == "__main__":
    print("=" * 45)
    print("  Facebook Bot – ריצה אחת" + ("  [DEMO]" if os.environ.get("BOT_DEMO") else ""))
    print("=" * 45)
    run_post_safe()
    print("\nסיום.")
    input("לחץ Enter לסגירה...")
