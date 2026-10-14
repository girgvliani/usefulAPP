"""Books for the paths beyond Scientist, Businessman and the family roles (design section 4): each a short
guide with sources plus a simple log. The app draws these logs from FORMS (no screen of its own), and
what you log feeds the matching path sub-class that day, like the first books.
"""
from app.services.books import Book, BookChapter

# ---- What each log records ------------------------------------------------------------------
# field: (type, ...limits, required): text max length · int min max · num min max · choice options · hhmm
FIELDS: dict[str, dict[str, tuple]] = {
    "run": {"km": ("num", 0.1, 100, True), "minutes": ("int", 1, 600, True), "effort": ("int", 1, 5, True), "note": ("text", 80, False)},
    "workout": {"focus": ("text", 60, True), "minutes": ("int", 1, 300, False), "heavier": ("choice", ("yes", "no"), True), "note": ("text", 120, False)},
    "weigh": {"kg": ("num", 30, 300, True), "note": ("text", 80, False)},
    "pages": {"words": ("int", 1, 50000, True), "minutes": ("int", 1, 600, False), "project": ("text", 60, False)},
    "practice": {"minutes": ("int", 1, 600, True), "what": ("choice", ("study", "speaking", "listening", "reading", "writing"), True),
                 "new_words": ("int", 0, 500, False)},
    "ship": {"what": ("text", 120, True), "type": ("choice", ("feature", "fix", "refactor", "docs", "other"), True), "link": ("text", 200, False)},
    "sketch": {"minutes": ("int", 1, 600, True), "what": ("choice", ("sketch", "study", "piece"), True), "note": ("text", 120, False)},
    "music": {"minutes": ("int", 1, 600, True), "piece": ("text", 80, False), "slow": ("choice", ("yes", "no"), True)},
    "money": {"what": ("choice", ("spent", "no_spend", "saved"), True), "amount": ("num", 0, 10_000_000, False), "note": ("text", 80, False)},
    "good": {"one": ("text", 140, True), "two": ("text", 140, False), "three": ("text", 140, False)},
    "night": {"bed": ("hhmm", True), "wake": ("hhmm", True), "quality": ("int", 1, 5, True), "screens_off": ("choice", ("yes", "no"), True)},
}

# What a log entry adds to the day: ("field", "section.key", amount) adds · ("set", "section.key", value)
# sets · ("sub", path sub-class key, amount or True)
FEEDS = {
    "run": lambda d: [("field", "body.run_km", d["km"]), ("sub", "runs", 1)],
    "workout": lambda d: [("sub", "strength", 1), ("sub", "sessions", 1)] + ([("sub", "overload", True)] if d["heavier"] == "yes" else []),
    "weigh": lambda d: [("set", "body.weight_kg", d["kg"]), ("sub", "weigh_in", True)],
    "pages": lambda d: [("sub", "words", d["words"])],
    "practice": lambda d: (
        [("sub", "study", d["minutes"])] if d["what"] in ("study", "writing") else
        [("sub", "speaking", 1)] if d["what"] == "speaking" else [("sub", "input", d["minutes"])]
    ) + ([("sub", "new_words", d["new_words"])] if d.get("new_words") else []),
    "ship": lambda d: [("sub", "shipped", 1)],
    "sketch": lambda d: [("sub", "practice", d["minutes"])] + (
        [("sub", "studies", 1)] if d["what"] == "study" else [("sub", "finished_art", 1)] if d["what"] == "piece" else []),
    "music": lambda d: [("sub", "music_practice", d["minutes"])] + ([("sub", "slow", True)] if d["slow"] == "yes" else []),
    "money": lambda d: [("sub", "tracked", True)] + (
        [("sub", "no_spend", True)] if d["what"] == "no_spend" else [("sub", "saved", True)] if d["what"] == "saved" else []),
    "good": lambda d: [("sub", "gratitude", True)],
    "night": lambda d: [("sub", "screens_off", True)] if d["screens_off"] == "yes" else [],
}


def _pace(d: dict) -> str:
    seconds = round(d["minutes"] * 60 / d["km"]) if d.get("km") else 0
    return f"{seconds // 60}:{seconds % 60:02d}/km" if seconds else ""


# How the app asks for an entry (title, then each field's label, unit, placeholder) and shows one (line)
FORMS: dict[str, dict] = {
    "run": {"title": "Log a run", "fields": {"km": ("Distance", "km", "5"), "minutes": ("Time", "min", "30"),
                                             "effort": ("How hard (1 easy, 5 all out)", "", "2"), "note": ("Note", "", "Easy loop in the park")},
            "line": lambda d: f"🏃 {d['km']:g} km · {d['minutes']} min · {_pace(d)} · effort {d['effort']}/5" + (f" · {d['note']}" if d.get("note") else "")},
    "workout": {"title": "Log a workout", "fields": {"focus": ("What you trained", "", "Upper body"), "minutes": ("Time", "min", "60"),
                                                     "heavier": ("Added weight or reps since last time?", "", ""), "note": ("Note", "", "Bench 60 kg × 5 × 3")},
                "line": lambda d: f"🏋️ {d['focus']}" + (f" · {d['minutes']} min" if d.get("minutes") else "") + (" · 📈 heavier" if d["heavier"] == "yes" else "")
                + (f" · {d['note']}" if d.get("note") else "")},
    "weigh": {"title": "Weigh in", "fields": {"kg": ("Weight", "kg", "82.5"), "note": ("Note", "", "Morning, after the bathroom")},
              "line": lambda d: f"⚖️ {d['kg']:g} kg" + (f" · {d['note']}" if d.get("note") else "")},
    "pages": {"title": "Log your writing", "fields": {"words": ("Words", "", "500"), "minutes": ("Time", "min", "30"), "project": ("On", "", "Novel, chapter 3")},
              "line": lambda d: f"✍️ {d['words']:,} words" + (f" · {d['minutes']} min" if d.get("minutes") else "") + (f" · {d['project']}" if d.get("project") else "")},
    "practice": {"title": "Log practice", "fields": {"minutes": ("Time", "min", "20"), "what": ("What you did", "", ""), "new_words": ("New words", "", "10")},
                 "line": lambda d: f"🗣️ {d['minutes']} min {d['what']}" + (f" · {d['new_words']} new words" if d.get("new_words") else "")},
    "ship": {"title": "Log something shipped", "fields": {"what": ("What shipped", "", "Login with Google"), "type": ("Kind", "", ""),
                                                          "link": ("Link", "", "https://github.com/…")},
             "line": lambda d: f"🚀 {d['what']} · {d['type']}"},
    "sketch": {"title": "Log a session", "fields": {"minutes": ("Time", "min", "30"), "what": ("What it was", "", ""), "note": ("Note", "", "Hands from life")},
               "line": lambda d: f"🎨 {d['minutes']} min · {d['what']}" + (f" · {d['note']}" if d.get("note") else "")},
    "music": {"title": "Log practice", "fields": {"minutes": ("Time", "min", "30"), "piece": ("Piece", "", "Clair de lune, bars 1-16"),
                                                  "slow": ("Practised slowly, fixing mistakes?", "", "")},
              "line": lambda d: f"🎼 {d['minutes']} min" + (f" · {d['piece']}" if d.get("piece") else "") + (" · 🐢 slow" if d["slow"] == "yes" else "")},
    "money": {"title": "Log a money moment", "fields": {"what": ("What", "", ""), "amount": ("Amount", "", "25"), "note": ("Note", "", "Groceries")},
              "line": lambda d: {"spent": "🧾 Spent", "no_spend": "🚫 No-spend day", "saved": "🏦 Saved"}[d["what"]]
              + (f" {d['amount']:g}" if d.get("amount") else "") + (f" · {d['note']}" if d.get("note") else "")},
    "good": {"title": "Three good things today", "fields": {"one": ("One", "", "A long talk with Mum"), "two": ("Two", "", ""), "three": ("Three", "", "")},
             "line": lambda d: "🙏 " + " · ".join(x for x in (d.get("one"), d.get("two"), d.get("three")) if x)},
    "night": {"title": "Log last night", "fields": {"bed": ("Lights out", "", "23:00"), "wake": ("Woke up", "", "07:00"),
                                                    "quality": ("How you slept (1 badly, 5 great)", "", "4"), "screens_off": ("Screens off an hour before?", "", "")},
              "line": lambda d: f"🌙 {d['bed']} → {d['wake']} · slept {d['quality']}/5" + (" · 📵" if d["screens_off"] == "yes" else "")},
}

RUN_LOG = Book(
    "run_log", "Run Log", "👟", "Log every run: distance, time and how hard it felt, and build up without breaking down.",
    unlock=(("runner", 1), ("athlete", 2)), kinds=("run",),
    chapters=(
        BookChapter("Slow down", "Most new runners run their easy runs too fast. Use the talk test: if you can speak in full sentences, the pace is "
                    "easy. It matches the intensity researchers measure in the lab surprisingly well.\n\nEasy runs build the engine without the "
                    "wear that hard runs bring.", "Foster et al., 2008"),
        BookChapter("Build slowly", "Bodies adapt, but tendons and bones adapt slower than lungs. Add distance a little at a time and take an "
                    "easier week every few weeks.\n\nThe famous '10% a week' rule isn't magic: in a trial it didn't prevent injuries by itself. "
                    "Listen to aches that stay the next morning.", "Buist et al., 2008"),
        BookChapter("Easy most days", "Endurance athletes spend about 80% of their training at low intensity and the rest hard. Do the same: "
                    "most runs easy, one harder session, one longer run.\n\nLog effort (1-5) with each run; most should be 2s.", "Seiler, 2010"),
    ),
)

STRENGTH_LOG = Book(
    "strength_log", "Strength Log", "🏋️", "A training log: what you trained, and whether you did a little more than last time.",
    unlock=(("lifter", 1), ("athlete", 1)), kinds=("workout",),
    chapters=(
        BookChapter("A little more", "Muscles grow and strength climbs when the work gets harder over time: a bit more weight, one more rep, "
                    "one more set. That's progressive overload.\n\nYou can only do more than last time if you know what last time was.",
                    "Schoenfeld et al., 2017 (review)"),
        BookChapter("Twice a week", "Training each muscle group about twice a week builds more muscle than once, for the same total work.\n\n"
                    "A simple split: upper body and lower body, each twice a week.", "Schoenfeld et al., 2016"),
        BookChapter("Rest is training", "Strength is built in recovery. Sleep, protein (about 1.6 g per kg a day) and a rest day between hard "
                    "sessions for the same muscles do as much as the lifting.", "Morton et al., 2018"),
    ),
)

WEIGH_IN = Book(
    "weigh_in", "Weigh-In Journal", "⚖️", "Weigh in regularly, read the trend not the day, and lose at a pace you can keep.",
    unlock=(("weight_loss", 1),), kinds=("weigh",),
    chapters=(
        BookChapter("Why weigh in", "People who weigh themselves regularly lose more weight and are better at keeping it off. It keeps the goal "
                    "in front of you without much effort.\n\nWeigh at the same time each time: in the morning, after the bathroom.",
                    "Zheng et al., 2015 (review)"),
        BookChapter("The daily noise", "Body weight swings by a kilo or two from day to day with water, salt and food in your stomach. One "
                    "high morning means nothing.\n\nWatch the weekly average instead: that's the real trend."),
        BookChapter("A healthy pace", "Losing about 0.5-1% of your body weight a week keeps most of your muscle and is easier to stick with. "
                    "Faster usually means more muscle lost and a harder rebound.", "Helms et al., 2014"),
    ),
)

DAILY_PAGES = Book(
    "daily_pages", "Daily Pages", "✍️", "Write a little every day: count the words, protect the time, let first drafts be messy.",
    unlock=(("writer", 1),), kinds=("pages",),
    chapters=(
        BookChapter("Small and daily", "Academic writers who wrote a little every day, on a schedule, produced several times more pages than "
                    "those who waited for inspiration or big free blocks.", "Boice, 1989"),
        BookChapter("Messy first drafts", "Every first draft is rough. Writing it badly is how you get to writing it well: you can't edit a "
                    "blank page.\n\nSeparate the two jobs: draft fast, edit later.", "Lamott, 1994"),
        BookChapter("Make it automatic", "Habits form by repeating a behaviour in the same context. In one study it took a median of 66 days "
                    "for a new habit to feel automatic. Same time, same place, every day.", "Lally et al., 2010"),
    ),
)

LANGUAGE_LOG = Book(
    "language_log", "Language Logbook", "🗣️", "Log your study, listening and speaking, and the words you pick up.",
    unlock=(("language", 1),), kinds=("practice",),
    chapters=(
        BookChapter("Input first", "We acquire a language mostly by understanding it: lots of listening and reading at a level you can just "
                    "about follow. Podcasts, series with subtitles, graded readers.", "Krashen, 1982"),
        BookChapter("Speak early", "Speaking makes you notice what you can't say yet, and that pushes learning. Start before you feel ready: "
                    "a tutor, a language exchange, talking to yourself.", "Swain, 1985"),
        BookChapter("Little and often", "Twenty minutes every day beats two hours on Sunday. Spread practice keeps more for longer.",
                    "Cepeda et al., 2006"),
    ),
)

BUILD_LOG = Book(
    "build_log", "Build Log", "🚀", "Ship small and often, and keep a record of what you shipped.",
    unlock=(("developer", 1),), kinds=("ship",),
    chapters=(
        BookChapter("Ship small", "Teams that deploy small changes often are faster and more stable, not less. Small changes are easier to "
                    "review, test and undo.", "Forsgren et al., 2018 (Accelerate)"),
        BookChapter("Done means shipped", "Code on your machine helps nobody. Count what reached users (or main), not what's 'almost done'."),
        BookChapter("Keep a log", "A record of what you shipped shows your progress, makes reviews and CVs easy, and on bad days reminds you "
                    "how much you've done."),
    ),
)

SKETCHBOOK = Book(
    "sketchbook", "Sketchbook", "🎨", "Make art daily: quick sketches, studies from life, finished pieces.",
    unlock=(("artist", 1),), kinds=("sketch",),
    chapters=(
        BookChapter("Quantity makes quality", "A ceramics teacher graded half the class on the number of pots they made and half on one perfect "
                    "pot. The best pots came from the quantity group: they practised while the others theorised.", "Bayles & Orland, 1993 (Art & Fear)"),
        BookChapter("Draw what you see", "Drawing from life (objects, people, places) trains you to see shapes and light instead of the "
                    "symbols your brain expects. Studies feed everything else."),
        BookChapter("Finish things", "Sketches teach, but finishing a piece teaches decisions: composition, edges, when to stop. Aim for one "
                    "finished piece a week."),
    ),
)

PRACTICE_JOURNAL = Book(
    "practice_journal", "Practice Journal", "🎼", "Log practice the way experts do: focused, slow when it matters, every day.",
    unlock=(("musician", 1),), kinds=("music",),
    chapters=(
        BookChapter("Deliberate practice", "The best violinists didn't just play more: they practised more deliberately, on what they couldn't "
                    "yet do, alone and with full attention.", "Ericsson et al., 1993"),
        BookChapter("Fix it on the spot", "Pianists who learned a passage best slowed down and fixed each mistake right away, instead of "
                    "playing it through again and again.", "Duke et al., 2009"),
        BookChapter("Every day", "Short daily practice beats a long weekly one. Your hands and ears consolidate between sessions.",
                    "Cepeda et al., 2006"),
    ),
)

MONEY_DIARY = Book(
    "money_diary", "Money Diary", "💸", "See where your money goes: spends, no-spend days, and saving first.",
    unlock=(("investor", 1),), kinds=("money",),
    chapters=(
        BookChapter("See where it goes", "Most people don't know where a good part of their money goes until they write it down. Two weeks "
                    "of tracking usually surprises."),
        BookChapter("Pay yourself first", "Saving happens when it's automatic and comes first, before you can spend it. Set up a transfer the "
                    "day you're paid.", "Thaler & Benartzi, 2004"),
        BookChapter("No-spend days", "A few days a week with no spending at all break the small habits that add up, and make you notice the "
                    "ones you'd really miss."),
    ),
)

GOOD_THINGS = Book(
    "good_things", "Three Good Things", "🙏", "Each evening, write three things that went well. Small, specific, true.",
    unlock=(("mindful", 1), ("connector", 2)), kinds=("good",),
    chapters=(
        BookChapter("The exercise", "Write down three things that went well today, and why. In a trial, people who did it for one week were "
                    "happier and less depressed for six months.", "Seligman et al., 2005"),
        BookChapter("Why it works", "The mind leans toward problems. Looking for good things trains attention the other way; people who "
                    "regularly note what they're grateful for report more wellbeing.", "Emmons & McCullough, 2003"),
        BookChapter("Be specific", "'My family' wears out fast. 'Dad called to ask about my exam' doesn't. The more specific, the more you "
                    "feel it again."),
    ),
)

SLEEP_DIARY = Book(
    "sleep_diary", "Sleep Diary", "🌙", "The tool sleep clinics start with: log lights out, waking and how you slept.",
    unlock=(("sleeper", 1),), kinds=("night",),
    chapters=(
        BookChapter("Why a diary", "A sleep diary is the standard tool of insomnia treatment (CBT-I): a week or two shows patterns your memory "
                    "smooths over.", "Carney et al., 2012"),
        BookChapter("Same time every day", "Going to bed and getting up at the same time, weekends included, is linked with better health and "
                    "mood, even at the same total sleep.", "Phillips et al., 2017"),
        BookChapter("Wind down", "Reading on a bright screen before bed delayed sleep and left people less alert the next morning. Put screens "
                    "away an hour before.", "Chang et al., 2015"),
    ),
)

LIBRARY = (RUN_LOG, STRENGTH_LOG, WEIGH_IN, DAILY_PAGES, LANGUAGE_LOG, BUILD_LOG, SKETCHBOOK, PRACTICE_JOURNAL, MONEY_DIARY,
           GOOD_THINGS, SLEEP_DIARY)

# Books the first paths already had, opened to the new ones too
MORE_UNLOCKS = {
    "deep_work": (("developer", 1), ("writer", 1), ("student", 1)),
    "spaced_repetition": (("student", 1), ("language", 1)),
    "calling_home": (("connector", 1),),
}
