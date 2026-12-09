# Life RPG: to-do

## Next up

### 0. Six categories ✅ built 2026-10-05, deployed + server/website committed 2026-10-06
- [x] Stats grouped into Mental, Physical, Practical, Cultural, Discipline, Social; TOTAL = average of the categories.
- [x] Phone: six-corner radar, category cards and pages, widget. Website: radar, category cards, trends. Terminal: grouped sheet.
- [x] Deployed: backend to Railway, website to Vercel (2026-10-06). Phone: on v0.6.

### 1. Classes that shape your stats (later: decided 2026-10-05 to collect more data first)
- [x] Research: isekai / anime class + rank systems and the psychology of typing people (2026-10-05, in chat).
- [ ] **Decide the classes** together: list, roles, primary + secondary, names.
- [x] **Questionnaire** built, deployed and pushed 2026-10-06 (server 0cbd15f, phone 41ea4ff, website daee8da; APK v0.7): what matters to you, life now, obstacles, story → priorities, focus areas and a plan with one-tap goals. Retake anytime, every attempt kept.
- [x] Peer group stored per attempt (age band, sex, build from BMI, fitness level), hidden from the apps: the basis for classes (user 2026-10-06: classes = ranking against people like you, not public yet).
- [ ] Classes: define them on top of the peer groups and rank users within them once there are enough users.
- [ ] For each class, decide what changes:
  - weights inside a stat (e.g. a "Monk" class weighs meditation more in MP)?
  - targets the stat is judged against (e.g. an athlete's step or push-up curve is harsher)?
  - which stats are the class's main ones (shown first, count more toward TOTAL)?
- [ ] How you get a class: picked at sign-up, suggested from your data, or earned (and can it change later?).
- [ ] Server: store the class on the profile, apply it in `backend/app/services/character_stats.py`, return it with `/stats/character`.
- [ ] App + website: show the class on the character card, let you pick or change it.

### 2. See and change what the app knows about you ✅ built + live 2026-10-06
- [x] **"About you"** screen on phone (v0.6) and website: profile, body, targets, and every value per day (phone vs. check-in).
- [x] Correct, give the phone's value back, or delete any day's value.
- [x] Shows which stats each value feeds (from the server's new `GET /daily-logs/fields`).
- [x] Backend deployed 2026-10-06 (GET /daily-logs/fields live).
- [x] APK v0.6 installed on the phone (2026-10-06).
- [x] Website deployed with About you + app colors; server part committed (d943c9a) 2026-10-06.
- [x] Website changes committed and pushed (d5c88a8, 2026-10-06).

### 3. Same features on the phone and the website
The website is behind the app (compared 2026-10-01):
- [x] Website catch-up built 2026-10-06, pushed 2026-10-07 (b9a8332), NOT deployed yet: Plan, stat pages, goals templates/deadline/edit, quests/milestones/projects/skills full editing, meal Fix, currency, restyle, separate pages.
- [ ] Website: **stat pages** (categories, tips, 30-day trend), like tapping the radar in the app.
- [ ] Website: goals: templates, deadline, edit.
- [ ] Website: milestones: create / edit / delete (it can only complete them now).
- [ ] Website: quests and projects: edit / delete, XP presets, grouped by due date.
- [ ] Website: Skills page: add / rename / delete (now a read-only list in Settings).
- [ ] Website: meals: "Fix" to correct portions.
- [ ] Website: Projects page says "Lari" everywhere; use the profile currency.
- [ ] Website: restyle To-dos / Projects / Milestones (still the old pre-revamp look).
- [ ] Website: split "Quests" (to-dos / projects / milestones tabs) to match the app's separate screens, or rename one of them.
- [ ] App: a **Streaks** screen (now only on the widget).
- [ ] App: 30-day trend for every stat at once, like the website's Character page.
- [x] Website uses the app's colors (2026-10-06): rank letters, a color per stat, card frames, flat background, nav highlight.
- [ ] Stat colors (now on the app and the website) fail the colorblind check (STA yellow vs H lime, too many hues); stat codes are always printed, but a passing palette would be better.
- [ ] Test everything on the real phone (Galaxy S23) and in the browser on desktop and phone.

## Friends ✅ built, deployed and pushed 2026-10-07
- [x] Friend codes + email requests, accept/decline/cancel, unfriend; 4 sharing switches (off by default, same for all friends); leaderboard (level, TOTAL, XP this week, most improved, categories); phone v0.9 + website.

## Global leaderboard ✅ built, deployed and pushed 2026-10-07
- [x] Everyone by level/XP (name, level, title, XP only), top 50 + your place; on by default with a hide switch; phone v0.10 + website.
- [x] Backend (0008) + website deployed; pushed 8606c02, 1a94672, frontend.
- [ ] Install APK v0.10.

## Chrome history ✅ built 2026-10-07 (NOT deployed / committed; needs migration 0009)
- [x] Website /browsing: upload Takeout BrowserHistory.json (read in the browser only), sites by host:port, category per site (saved), estimated minutes, by-day, Shorts, top searches; daily totals saved as the "browser" day section (About you shows them). Report only for now.
- [ ] Deploy backend + website; APK v0.11 (About you says "imported").
- [ ] Later: Chrome on the phone too? Feed Focus/INT from it?

## Customization + daily tips (stage 1 ✅ built 2026-10-07, NOT deployed / committed; needs migration 0010)
- [x] Unlock ladder: LV 7 parts off, 15 weights, 20 personal targets (progress only, scoring stays standard), 25 move stats, 30 own check-in questions, 40 own stats, 50/75/100/250/500 ??? , 1000 Genius (title too).
- [x] LV 7: turn parts off (re-scored on the rest, drains still count); friends/leaderboards use standard stats.
- [x] Daily tips: morning (biggest gain, weighted by questionnaire priorities) + evening (streak at risk / steps / check-in / wind down); phone notifications at chosen hours (default 9:00 and 18:00), tip card on Character (phone + web).
- [ ] Stage 2: weights (LV 15), personal targets (LV 20), move stats between categories (LV 25).
- [ ] Stage 3: own check-in questions (LV 30), own stats (LV 40).
- [ ] Level-up message naming what was just unlocked.

## Nickname + Baby Steps ✅ built 2026-10-07 (NOT deployed / committed; needs migration 0011)
- [x] Nickname, and "Friends and the leaderboard see you as" nickname (default) / your name / just your code (falls back to the code until a nickname is set). Phone Settings + website Settings.
- [x] Dave Ramsey's 7 Baby Steps (Plan → 💰 Baby Steps, phone + website /money): step you're on, progress per step, debt snowball (smallest first), steps that don't apply skipped. Wealth = income goal 50% + Baby Steps 50% (in order; 4-6 together).
- [ ] Deploy backend (0009-0011) + website; install APK v0.13.
- [ ] Later: projects completed could add to the emergency fund / debt payments automatically?

## Achievements, stories, photos, rep counter ✅ built 2026-10-07 (NOT deployed / committed; needs migration 0012)
- [x] 64 achievements in 12 stories, all from checkable data, all visible with how to get them + bonus XP; titles to wear ("Jr. Goggins" = a marathon from Health Connect); hex badges (tier colours, white silhouettes, Legend shine); unlock pop-up on phone + web, notification after a background sync.
- [x] Profile photos (phone gallery / website upload; server re-encodes, no EXIF); shown with your name to friends + leaderboard.
- [x] Friends: new "Achievements" sharing switch (count + latest badges).
- [x] Phone rep counter (☰ → Rep counter): CameraX + ML Kit pose on the phone, push-ups / squats / sit-ups, adds the set to today. Running distance now read from Health Connect (new Distance permission: Settings → allow).
- [ ] Deploy backend (0009-0012) + website; install APK v0.14; allow the new Health Connect permission.
- [ ] Try the rep counter for real and tune the angles if it miscounts (RepCounter.kt thresholds).
- [ ] Later: more achievements as new data appears (only things we can check); rep counter on the website?

## Fasting ✅ built 2026-10-07 (NOT deployed / committed; needs migration 0013)
- [x] Intermittent (14:10, 16:8, 18:6, 20:4, OMAD) + extended (24/36/48/72 h): live timer ring, stages, goal time, eating window, start now or earlier, change start, end early (confirm), history, totals; phone notification at the goal; Character shows a running fast.
- [x] XP 1/hour (max 60) for completed fasts; DIS "Fasts kept" + H "Fasting rhythm" (5 a week), only for people who fast; The Fast story (7 achievements, titles Disciplined Eater, Iron Stomach, Desert Monk).
- [ ] Deploy backend (0013) + website; install APK v0.15.

## Manage finances ✅ built 2026-10-07 (NOT deployed / committed; needs migration 0014)
- [x] Subscriptions and bills: amount + currency, weekly/monthly/quarterly/yearly, next due, category, automatic vs paid by hand, paused; totals per currency (month/year/next 30 days), by category, upcoming list; Mark paid; phone reminder at 9:00 the chosen days before. Phone ☰ → Manage finances, website /finances, Plan cards. Baby Steps untouched.
- [ ] Deploy backend (0013 + 0014) + website; install APK v0.16.
- [ ] Later? Count subscriptions in Wealth, a yearly "you spend X on streaming" review, currency conversion.

## Study books: Technology and Production, 1965 ✅ built 2026-12-06 (NOT deployed / committed; needs migration 0024)
- [x] Server: study books (free), 97 lessons with audio stretches, 445 cards (Anki-style), chapter/book tests, learning plan; study time grows Science and the leaves (tests/study_test.py).
- [x] Phone (usefulAPP-expo 1.2.0): plan, chapter reader with "Play this part", background audio with lock-screen controls, save chapters offline, reviews, tests.
- [ ] Put the MP3s on homeserver (`tailscale serve`), set `STUDY_AUDIO_BASE` on Railway.
- [ ] Deploy backend (0024); build and install APK 1.2.0 (expo-audio is native).
- [x] Server: your own study cards (`/study/{key}/my-cards`, migration 0025) and today's cards first in the morning tip (tests/study_own_cards_test.py).
- [ ] Phone (usefulAPP-expo): "Add card" form (front, back, chapter) on the plan / chapter / review screens, and a My cards list with edit and delete.
- [ ] Deploy backend (0025).
- [ ] Next books: `scripts/import_study_book.py <site> <key> ...`, then write cards.json.

## Waiting on a decision
- [ ] **Customize categories** per account (which stat goes in which category), asked 2026-10-06.
- [ ] **Import Linear tasks** completed since 14 Sep as done quests: CSV export (preferred) or screenshots; needs a server import with real completion dates; XP or not?
- [ ] **Starting point from old data**: read months of screen time, steps and weight to estimate where you started. Should past days earn XP, or only show a baseline? (Recommended: baseline only.)
- [ ] **Special ranks** beyond F→SSS: ideas still to come.
- [ ] **App updates without a cable**: a fixed signing key (one last uninstall) plus an in-app "Update available" download.
- [ ] Connect Vercel to GitHub so the website deploys on push (now `vercel deploy --prod` by hand).

## Not deployed / not committed yet
- [x] Backend: allow PATCH from the website (CORS) — deployed + pushed 2026-10-07 (7df5c4c).
- [x] Phone: quest Done / milestone + project Complete fixed (6f838ae), in APK v0.9.
- [x] Website deployed 2026-10-07 (catch-up + Friends + global leaderboard).
- [x] Phone app 0.6 committed and pushed (40b36f2, 2026-10-06).

## Later ideas
- [ ] Meals phase 2: find food photos in the gallery automatically.
- [ ] Point the terminal app (`life_rpg.py`) at the server instead of its JSON file.
- [ ] Fill in your own life data (questionnaire never answered).
- [ ] Home server option (old PC) with docker-compose, if Railway stops being enough.
