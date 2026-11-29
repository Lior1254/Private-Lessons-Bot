# ===================================================
# join_groups.py – שולח בקשת הצטרפות לכל קבוצה ב-config שאתה עוד לא חבר בה.
# אם הקבוצה שואלת שאלות או מבקשת לאשר חוקים – לא עונה ולא שולח, רק מדווח (את זה עושים לבד).
# תוצאה: logs/join_results.txt
# ===================================================
import os, time
from datetime import datetime
from selenium.webdriver.common.keys import Keys
import bot

def click_join(driver):
    return driver.execute_script("""
        const b = [...document.querySelectorAll('div[role=button], a[role=button]')]
          .find(x => arguments[0].includes((x.innerText||'').trim()));
        if (!b) return false; b.click(); return true;""", bot.JOIN_TEXTS)

def dialog_open(driver):
    return driver.execute_script("""
        const d = [...document.querySelectorAll('div[role=dialog]')].filter(x => x.offsetParent !== null);
        return d.length ? d[d.length-1].innerText.slice(0, 200) : '';""")

def main():
    cfg = bot.load_config()
    lines = [f"Join run {datetime.now():%d/%m/%Y %H:%M}"]
    driver = bot.create_driver()
    try:
        bot.ensure_logged_in(driver)
        for g in cfg["groups"]:
            driver.get(f"https://www.facebook.com/groups/{g['id']}")
            time.sleep(5)
            state = bot.membership(driver)
            if state == "member":
                res = "✅ already a member"
            elif state == "requested":
                res = "⏳ join request already sent – waiting for the admin"
            elif not click_join(driver):
                res = "❓ could not find the Join button"
            else:
                time.sleep(4)
                d = dialog_open(driver)
                if d:
                    res = "✋ group asks questions / rules – open it and join yourself: " + " ".join(d.split())[:120]
                    try: driver.find_element("tag name", "body").send_keys(Keys.ESCAPE)
                    except Exception: pass
                else:
                    after = bot.membership(driver)
                    res = {"member": "✅ joined", "requested": "⏳ join request sent – waiting for the admin"}.get(after, "❓ clicked Join, not sure it worked")
            line = f"{res}  |  {g['name']}  |  https://www.facebook.com/groups/{g['id']}"
            print(line); lines.append(line)
            time.sleep(3)
    finally:
        try: driver.quit()
        except Exception: pass
    with open("logs/join_results.txt", "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")

if __name__ == "__main__":
    main()
