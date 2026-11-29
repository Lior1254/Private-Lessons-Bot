# ===================================================
# find_groups.py – מחפש קבוצות פייסבוק חדשות לשיעורים פרטיים (בעיקר אונליין/זום)
# רק קורא ומחפש – לא מצטרף לשום קבוצה ולא מפרסם כלום.
# תוצאה: logs/found_groups.csv  (Claude קורא אותו ומציג לך לפני שמוסיפים)
# ===================================================
import os, re, csv, json, time, urllib.parse
from datetime import datetime
import bot

QUERIES = [
    "שיעורים פרטיים בזום", "מורים פרטיים אונליין", "שיעורים פרטיים אונליין", "מורה פרטי בזום",
    "שיעורים פרטיים", "מורים פרטיים", "מורה פרטי", "שיעורי עזר",
    "מורה פרטי מתמטיקה", "שיעורים פרטיים במתמטיקה", "מורה פרטי פיזיקה", "מורה פרטי מדעי המחשב",
    "הכנה לבגרות", "בגרות במתמטיקה", "שיעורים פרטיים באר שבע", "online tutoring israel",
]

def parse_card(text):
    t = " ".join(text.split())
    members = re.search(r"([\d.,]+\s*[KM]?)\s*(members|חברים|חברות)", t)
    if not members:
        members = re.search(r"(members|חברים)\s*[·:]?\s*([\d.,]+\s*[KM]?)", t)
    posts = re.search(r"([\d+]+\s*(posts? a (day|week|month)|פוסטים ב(יום|שבוע|חודש)|פוסטים ליום))", t)
    privacy = "public" if re.search(r"Public|ציבורית", t) else ("private" if re.search(r"Private|פרטית", t) else "")
    joined = "yes" if re.search(r"\bJoined\b|הצטרפת|חבר/ה|You're a member|Visit", t) else ""
    return (members.group(1) if members and members.group(1)[0].isdigit() else (members.group(2) if members else ""),
            posts.group(1) if posts else "", privacy, joined, t[:220])

def main():
    os.makedirs("logs", exist_ok=True)
    known = {g["id"] for g in bot.load_config()["groups"]} | {g["id"] for g in bot.load_config().get("_groups_disabled", [])}
    found = {}
    driver = bot.create_driver()
    try:
        bot.ensure_logged_in(driver)
        for q in QUERIES:
            print(f"מחפש: {q}")
            driver.get("https://www.facebook.com/search/groups/?q=" + urllib.parse.quote(q))
            time.sleep(5)
            for _ in range(4):
                driver.execute_script("window.scrollBy(0, 3000)"); time.sleep(2)
            cards = driver.execute_script(r"""
                const out = [];
                for (const a of document.querySelectorAll('a[href*="/groups/"]')) {
                  const m = a.href.match(/facebook\.com\/groups\/([^\/?#]+)/);
                  if (!m || ['feed','discover','joins','create','search'].includes(m[1])) continue;
                  const name = (a.innerText || '').trim();
                  if (!name || name.length > 120) continue;
                  let el = a, text = '';
                  for (let i = 0; i < 12 && el; i++) {
                    el = el.parentElement;
                    if (!el) break;
                    const t = el.innerText || '';
                    if (/members|חברים|חברות/.test(t) && t.length < 700) { text = t; }
                    if (t.length > 700) break;
                  }
                  out.push([m[1], name.split('\n')[0], text]);
                }
                return out;""")
            for gid, name, text in cards:
                if gid in known or gid in found: 
                    if gid in found and q not in found[gid]["queries"]: found[gid]["queries"].append(q)
                    continue
                members, posts, privacy, joined, snippet = parse_card(text)
                found[gid] = {"id": gid, "name": name, "members": members, "activity": posts,
                              "privacy": privacy, "joined": joined, "queries": [q], "card": snippet}
            print(f"   סה\"כ קבוצות חדשות עד עכשיו: {len(found)}")
    finally:
        try: driver.quit()
        except Exception: pass
    with open("logs/found_groups.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=["id", "name", "members", "activity", "privacy", "joined", "queries", "card"])
        w.writeheader()
        for g in found.values():
            g = dict(g); g["queries"] = " | ".join(g["queries"]); w.writerow(g)
    print(f"\nנמצאו {len(found)} קבוצות חדשות. נשמר ב-logs/found_groups.csv")

if __name__ == "__main__":
    main()
