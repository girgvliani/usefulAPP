"""Turns a study-companion site (index.html, chapter-NN.html, audio/chNN.mp3) into the book.json the
server reads (app/content/study/<key>/book.json). The cards are written separately, as cards.json.

    python scripts/import_study_book.py <site folder> <key> --name "..." --icon ⚙️ --skill science

Each lesson becomes a list of blocks the app draws natively:
  {"p": text}              a paragraph; **bold** marks the site's <b>
  {"cue": label, "text"}   "In your book", "Sketch this", ...
  {"now": text}            the "Then and now" note
  {"figure": svg, "caption"}             a diagram, CSS classes inlined as attributes
  {"steps": [svg layer...], "texts": [...], "view_box", "caption"}   a drawing shown step by step
  {"widget": name, "caption"}            something the site drew with code (the app has its own)
The audio is not copied: it is served from STUDY_AUDIO_BASE/<key>/<file>.
"""
import argparse
import html
import json
import re
import sys
from pathlib import Path

XML_ENTITIES = {"amp", "lt", "gt", "quot", "apos"}
WIDGETS = {"gearpair": "gearpair"}  # a figure's <div id> → the app's own version
SKIP_FIGURES = {"drawgear"}  # paper-and-pencil exercises the app leaves to the book


# ---- MP3 length: walk the frames (works for CBR and VBR) -----------------------------------------

BITRATES = {  # (MPEG version 1?, layer 3): kbps by index
    True: [0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320],
    False: [0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160],
}
RATES = {3: [44100, 48000, 32000], 2: [22050, 24000, 16000], 0: [11025, 12000, 8000]}


def mp3_seconds(path: Path) -> float:
    data = path.read_bytes()
    i = 0
    if data[:3] == b"ID3":
        i = 10 + ((data[6] & 0x7F) << 21 | (data[7] & 0x7F) << 14 | (data[8] & 0x7F) << 7 | (data[9] & 0x7F))
    seconds = 0.0
    while i + 4 <= len(data):
        b1, b2, b3 = data[i + 1], data[i + 2], data[i + 3]
        if data[i] != 0xFF or (b1 & 0xE0) != 0xE0:
            i += 1
            continue
        version, layer = (b1 >> 3) & 3, (b1 >> 1) & 3
        bitrate_i, rate_i, padding = b2 >> 4, (b2 >> 2) & 3, (b2 >> 1) & 1
        if version == 1 or layer != 1 or bitrate_i in (0, 15) or rate_i == 3:
            i += 1
            continue
        v1 = version == 3
        rate = RATES[version][rate_i]
        samples = 1152 if v1 else 576
        size = (samples // 8) * BITRATES[v1][bitrate_i] * 1000 // rate + padding
        seconds += samples / rate
        i += size
    return round(seconds, 1)


# ---- HTML → blocks ---------------------------------------------------------------------------------

def text_of(fragment: str) -> str:
    """Inline HTML → plain text, with <b>/<strong> as **bold**"""
    fragment = re.sub(r"<br\s*/?>", " ", fragment)
    fragment = re.sub(r"</?(b|strong)>", "**", fragment)
    fragment = re.sub(r"<[^>]+>", "", fragment)
    return re.sub(r"\s+", " ", html.unescape(fragment)).strip()


def css_classes(page: str) -> dict[str, dict[str, str]]:
    """Single-class rules from the page's <style>: {class: {property: value}}"""
    rules: dict[str, dict[str, str]] = {}
    for style in re.findall(r"<style>([\s\S]*?)</style>", page):
        for name, body in re.findall(r"(?m)^\.([\w-]+)\{([^}]*)\}", style):
            props = {}
            for decl in body.split(";"):
                if ":" not in decl:
                    continue
                prop, value = (s.strip() for s in decl.split(":", 1))
                if prop == "font":  # "600 12px system-ui,sans-serif" → weight and size
                    parts = value.split()
                    if re.fullmatch(r"\d{3}|bold", parts[0]):
                        props["font-weight"] = parts.pop(0)
                    size = re.match(r"([\d.]+)px", parts[0]) if parts else None
                    if size:
                        props["font-size"] = size.group(1)
                else:
                    props[prop] = value.removesuffix("px")
            rules[name] = props
    return rules


def svg_of(svg: str, rules: dict) -> str:
    """CSS classes and style="" → presentation attributes (react-native-svg reads no CSS). Like the
    browser: a class beats an attribute, and style="" beats both."""
    def element(m: re.Match) -> str:
        tag, attrs, close = m.group(1), m.group(2), m.group(3)
        found = dict(re.findall(r'([\w:-]+)="([^"]*)"', attrs))
        props: dict[str, str] = {}
        for name in found.pop("class", "").split():
            props.update(rules.get(name, {}))
        for decl in found.pop("style", "").split(";"):
            if ":" in decl:
                prop, value = (s.strip() for s in decl.split(":", 1))
                props[prop] = value.removesuffix("px")
        for drop in ("role", "aria-label", "data-step"):
            found.pop(drop, None)
        merged = {**found, **props}
        out = "".join(f' {k}="{v}"' for k, v in merged.items())
        return f"<{tag}{out}{close}>"

    svg = re.sub(r"<([a-zA-Z]+)((?:\s+[\w:-]+=\"[^\"]*\")*)\s*(/?)>", element, svg)
    svg = re.sub(r"&(\w+);", lambda m: m.group(0) if m.group(1) in XML_ENTITIES else html.unescape(m.group(0)), svg)
    return re.sub(r"\s*\n\s*", "", svg)


def figure_block(fig: str, rules: dict) -> dict | None:
    caption = re.search(r"<figcaption>([\s\S]*?)</figcaption>", fig)
    caption = text_of(caption.group(1)) if caption else None
    host = re.search(r'<div id="([\w-]+)"', fig)
    if host and host.group(1) in SKIP_FIGURES:
        return None
    if host and host.group(1) in WIDGETS:
        return {"widget": WIDGETS[host.group(1)], "caption": caption}
    svg = re.search(r"<svg[\s\S]*?</svg>", fig)
    if not svg:
        raise ValueError(f"A figure with no drawing: {fig[:200]}")
    if 'class="stepdraw"' in fig:
        texts = json.loads(html.unescape(re.search(r'data-texts="([^"]*)"', fig).group(1)))
        view_box = re.search(r'viewBox="([^"]+)"', svg.group(0)).group(1)
        layers = re.findall(r'<g data-step="\d+">[\s\S]*?</g>(?=\s*<g data-step|\s*</svg>)', svg.group(0))
        if len(layers) != len(texts):
            raise ValueError(f"{len(layers)} layers for {len(texts)} steps")
        return {"steps": [svg_of(layer, rules) for layer in layers], "texts": texts, "view_box": view_box, "caption": caption}
    return {"figure": svg_of(svg.group(0), rules), "caption": caption}


def lesson_blocks(section: str, rules: dict) -> list[dict]:
    blocks = []
    parts = re.finditer(r'<figure[\s\S]*?</figure>|<div class="now[^"]*">([\s\S]*?)</div>|<div class="cue"><b>([^<]*)</b>([\s\S]*?)</div>'
                        r'|<p class="say">([\s\S]*?)</p>', section)
    for m in parts:
        if m.group(0).startswith("<figure"):
            block = figure_block(m.group(0), rules)
            if block:
                blocks.append(block)
        elif m.group(1) is not None:
            blocks.append({"now": re.sub(r"^\*\*Then and now\.\*\*\s*", "", text_of(m.group(1)))})
        elif m.group(2) is not None:
            blocks.append({"cue": text_of(m.group(2)).rstrip(":"), "text": text_of(m.group(3))})
        else:
            blocks.append({"p": text_of(m.group(4))})
    return blocks


def chapter(site: Path, n: int, card: dict, duration: float | None) -> dict:
    page = (site / f"chapter-{n:02d}.html").read_text(encoding="utf-8")
    rules = css_classes(page)
    title = text_of(re.search(r"<h1>([\s\S]*?)</h1>", page).group(1))
    sections = re.findall(r'<section class="lesson" id="([\w-]+)">([\s\S]*?)</section>', page)
    lessons = []
    for i, (_, body) in enumerate(sections):
        start = re.search(r'class="playpart" data-t="([\d.]+)"', body)
        lessons.append({
            "id": f"c{n:02d}l{i + 1:02d}",
            "title": text_of(re.search(r"<h2[^>]*>([\s\S]*?)</h2>", body).group(1)).rstrip("."),
            "start": float(start.group(1)) if start else None,
            "blocks": lesson_blocks(body, rules),
        })
    for i, lesson in enumerate(lessons):  # a lesson's audio runs until the next one starts
        later = [x["start"] for x in lessons[i + 1:] if x["start"] is not None]
        lesson["end"] = later[0] if later else duration if lesson["start"] is not None else None
    return {"index": n, "title": title, "tag": card["tag"], "blurb": card["blurb"],
            "audio": {"file": f"ch{n:02d}.mp3", "seconds": duration} if duration else None, "lessons": lessons}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("site", type=Path)
    parser.add_argument("key")
    parser.add_argument("--name", required=True)
    parser.add_argument("--icon", required=True)
    parser.add_argument("--skill", required=True, help="the skill branch studying it grows")
    parser.add_argument("--blurb", required=True)
    parser.add_argument("--out", type=Path, default=Path(__file__).parent.parent / "app" / "content" / "study")
    args = parser.parse_args()

    index = (args.site / "index.html").read_text(encoding="utf-8")
    cards = {}
    for href, inner in re.findall(r'<a class="card[^"]*" href="chapter-(\d+)\.html">([\s\S]*?)</a>', index):
        cards[int(href)] = {"tag": text_of(re.search(r'<div class="tag">([\s\S]*?)</div>', inner).group(1)),
                            "blurb": text_of(re.search(r"<p>([\s\S]*?)</p>", inner).group(1))}
    chapters = []
    for n in sorted(cards):
        mp3 = args.site / "audio" / f"ch{n:02d}.mp3"
        chapters.append(chapter(args.site, n, cards[n], mp3_seconds(mp3) if mp3.exists() else None))
    book = {"key": args.key, "name": args.name, "icon": args.icon, "skill": args.skill, "blurb": args.blurb, "chapters": chapters}
    out = args.out / args.key
    out.mkdir(parents=True, exist_ok=True)
    (out / "book.json").write_text(json.dumps(book, ensure_ascii=False, indent=1), encoding="utf-8")
    lessons = sum(len(c["lessons"]) for c in chapters)
    minutes = sum((c["audio"] or {}).get("seconds", 0) for c in chapters) / 60
    print(f"{out / 'book.json'}: {len(chapters)} chapters, {lessons} lessons, {minutes:.0f} minutes of audio", file=sys.stderr)


if __name__ == "__main__":
    main()
