# 📅 Content plan – which texts and image to post, and when

**Why:** the same 10 texts and one image ran from 20/10 to the end of December. People in the groups already know
them, admins delete repeats, and leads dropped after the first weeks. So we change the post every few weeks,
and match it to what students are worried about right now.

## The two sets
| Set | Texts | Images |
|---|---|---|
| **Old (general)** | `posts/texts/post1-10.txt` | `posts/images/שיעורים פרטיים - חדש.png` (cream + yellow) |
| **Exam season** | `posts/texts_b/b1-b7.txt` | `posts/images_b/` – **A** blue `תקופת מבחנים - כחול.png` + **C** mint `תקופת מבחנים - מנטה.png` (random) |
| Spare (not used) | `posts/texts_later/b8.txt` (second half of the year – for February) | `posts/images_spare/` – B purple, old dark exam image |

Image sources (HTML, easy to change colors/text): `posts/design/`.

## Timeline
| Dates | Post this | Why |
|---|---|---|
| **27/12/2026 – 12/01/2027** | **Exam set** (b1–b7, images A + C) | Math winter bagrut is on **11–12/01/2027** (b2 says this date) |
| **13/01 – 30/01/2027** | **Exam set without b2** | Bagrut is over, but end-of-half-year (סוף מחצית) exams are still on |
| **31/01 – 20/02/2027** | **Old set + b8** | Second half of the year starts; the old set hasn't been seen for 5 weeks, so it feels new again |
| **From 21/02/2027** | Switch sets **every 3 weeks**, and add a new image or 2–3 new texts **once a month** | Nothing should run more than ~3 weeks in a row |
| **From ~03/05/2027** | **Exam set again** (update the date in b2) | Summer bagrut: **26–27/05/2027** |

Exam dates checked on 26/12/2026 (teacher-ai.co.il, mode53.com, high-q.co.il). The Ministry of Education
can still move dates, so check again before writing a date in a post.

**The bot switches by itself** on these dates (`content_plan` in `config.json`, live since 26/12/2026),
and sends a **📅 Content switch** message to Discord on each date (`reminders` in `config.json`).
From 21/02/2027 there is no new content yet, so the bot stays on the old set until Lior and Claude make some.

**Images:** when a folder has 2 images, they switch **every 2 days** (blue, blue, mint, mint…). The posting hour
changes every day, so each image gets both 16:30 and 20:30, which keeps the comparison fair.
Each run's set and image is saved in `logs/content_log.csv`, and the Discord report shows a 🖼 **Post set** line.

## ✍️ How every post text is built (tested on Facebook 26/12/2026)
Facebook hides the text behind **"עוד"** (See more). On a **phone it shows only ~2 lines**, on a computer ~4.
So the top 2 lines must do all the work:

| Line | What | Rule |
|---|---|---|
| 1 | **Hook** | A problem the reader feels now. **Max ~35 characters** – one line on a phone |
| 2 | `💬 וואטסאפ: wa.me/972508335788` | **The link only.** Facebook makes it blue – one tap opens WhatsApp. A plain phone number can't be clicked |
| 3 | `🎁 שיעור ראשון רק 50 ₪ (במקום 100)` | The offer (seen on a computer; on a phone the image shows it big) |
| then | blank line, 2–3 lines of details, blank line | |
| end | `📍 place · 💻 Zoom` / `💰 100 ₪ לשעה, בלי התחייבות` / `📞 או בטלפון: 050-8335788` | |

- Groups with `"no_links": true` get the same text, with the link turned into the number automatically (`strip_links()`).
- **Image:** the number is big in the green bar. "הקש כדי לתייג מיקום" on top of it is shown **only to Lior** (the person who posted), not to others.
- Use only things that are true (no fake reviews or promises). Lior confirmed on 26/12: 5 units a year ago, Zoom sometimes even the same evening.

## 🧪 Tests and alerts (26/12/2026)
- 4 test runs on the 2 demo groups (`test_live.bat`), all ✅ published. The final text layout was checked by Lior on the phone: the link shows before "עוד" and opens WhatsApp.
- Demo groups may post **on Shabbat** (Lior's own groups). Real groups still stop for Shabbat.
- **"The bot didn't run" alert:** healthchecks.io → Discord + email. Tested on 26/12 15:10 with a `/fail` signal; the real run at 20:30 sets it back to "up".
- **"Missed runs" report** (`missed.py`): explains from Windows' records why days were missed. Tested 11/12.

## 📊 Who contacted Lior (leads)
Goal: know which set, which image and which groups really bring students.

- Every **Sunday** the bot sends a **📋 Weekly check** to Discord: "did anyone message you this week?"
- Lior tells Claude: **date**, **where they saw the post** (which group / Facebook / a friend), **subject + grade**, and **did they book a lesson**.
- Claude writes it to `logs/leads.csv` (not on GitHub). **No names or phone numbers.**
- After a month: compare leads per set and per group, and decide what to keep.

Known so far: after the big change (~late November 2026) 3–4 people messaged in the first weeks, then it went quiet;
1 more person on 25/12/2026.
