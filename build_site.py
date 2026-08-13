"""Generates the interactive reader: one HTML page per chapter plus an index.

Each page carries only the words of its own chapter, and each chapter ships a
small JSON dictionary holding just the words that chapter uses. That keeps a
page around 250 KB instead of the 28 MB single-file build this replaces.
"""

import argparse
import html
import json
import logging
import os
import re
import shutil
from typing import Dict, List

import book_parser
import dict_builder
from book_parser import Chapter

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

LEXICON_PATH = "assets/lexicon.json"
OUTPUT_DIR = "dist"

ARABIC_RE = re.compile(r"[؀-ۿ]")

POS_AR = {
    "Noun": "اسم",
    "Verb": "فعل",
    "Adjective": "صفة",
    "Adverb": "ظرف",
    "Article": "أداة تعريف",
    "Pronoun": "ضمير",
    "Preposition": "حرف جر",
    "Conjunction": "أداة ربط",
    "Interjection": "أداة تعجب",
    "Number": "عدد",
    "Name": "اسم علم",
    "Particle": "أداة",
    "Other": "أخرى",
    "Unknown": "",
}


def has_arabic(value: str) -> bool:
    return bool(value) and bool(ARABIC_RE.search(value))


# Gutenberg marks italics by wrapping a run in underscores.
ITALIC_RE = re.compile(r"_([^_]+)_")


def _render_run(text: str, known: set) -> str:
    out = []
    for surface, key, is_word in book_parser.tokenise(text):
        escaped = html.escape(surface)
        if is_word and key in known:
            out.append(f'<w data-k="{html.escape(key, quote=True)}">{escaped}</w>')
        else:
            out.append(escaped)
    return "".join(out)


def render_paragraph(paragraph: str, known: set) -> str:
    """Wraps every dictionary-backed word in a clickable span."""
    out = []
    cursor = 0
    for match in ITALIC_RE.finditer(paragraph):
        if match.start() > cursor:
            out.append(_render_run(paragraph[cursor:match.start()], known))
        out.append(f"<em>{_render_run(match.group(1), known)}</em>")
        cursor = match.end()
    if cursor < len(paragraph):
        out.append(_render_run(paragraph[cursor:], known))
    return f"<p>{''.join(out)}</p>"


def chapter_lexicon(chapter: Chapter, lexicon: Dict, known: set) -> Dict:
    """The subset of the lexicon this chapter actually needs."""
    subset = {}
    for paragraph in chapter.paragraphs:
        for _, key, is_word in book_parser.tokenise(paragraph):
            if is_word and key in known and key not in subset:
                entry = lexicon[key]
                item = {
                    "t": entry.get("translation", ""),
                    "p": POS_AR.get(entry.get("pos", "Unknown"), ""),
                    "d": entry.get("definition", ""),
                }
                # Curated entries are hand-checked; the rest are inherited
                # machine output and are flagged as such in the tooltip.
                if entry.get("curated"):
                    item["v"] = 1
                subset[key] = item
    return subset


def chapter_coverage(chapter: Chapter, curated: set) -> float:
    """Share of the chapter's running words that have a hand-written entry."""
    total = 0
    covered = 0
    for paragraph in chapter.paragraphs:
        for _, key, is_word in book_parser.tokenise(paragraph):
            if is_word and key:
                total += 1
                if key in curated:
                    covered += 1
    return 100 * covered / total if total else 0.0


def coverage_status(percent: float) -> tuple:
    """Traffic-light bucket and the figure to print, derived together.

    Green means every word in the chapter has a hand-written entry — nothing
    less, so a 99.6% chapter is never rounded up into looking finished. The
    remaining buckets key off the printed number, so two chapters showing the
    same percentage always carry the same colour.
    """
    if percent >= 99.995:
        return "done", 100
    shown = min(round(percent), 99)
    return ("partial" if shown >= 90 else "weak"), shown


STATUS_LABEL = {
    "done": "مترجم بالكامل",
    "partial": "ترجمة جزئية",
    "weak": "يحتاج مراجعة",
}

# A plain-language orientation for a reader starting the novel. The opening
# section stays spoiler-free; everything past it sits behind a second click.
STORY_MODAL = """
<div id="story-overlay" hidden>
  <div id="story-card" role="dialog" aria-modal="true" aria-labelledby="story-title">
    <button id="story-close" type="button" aria-label="إغلاق">&times;</button>
    <p class="story-eyebrow">قصة الرواية · بشكل مبسّط</p>
    <h2 id="story-title">كونت مونتي كريستو</h2>

    <h3>البداية</h3>
    <p>
      في مرسيليا سنة ١٨١٥، بحّار شاب اسمه <b>إدمون دانتيس</b> يعود من رحلة وكل
      شيء في حياته يسير على ما يرام: على وشك أن يُرقّى قبطانًا للسفينة، وعلى
      وشك أن يتزوج حبيبته <b>مرسيدس</b>.
    </p>
    <p>
      لكن ثلاثة رجال حوله لا يحتملون هذا الحظ. <b>دانغلار</b> يطمع في منصبه،
      و<b>فرناند</b> يريد مرسيدس لنفسه، و<b>كادروس</b> جار حاقد يشرب ولا
      يمنع. يكتب هؤلاء وشاية كاذبة تتهم دانتيس بالتآمر لصالح نابليون المنفيّ.
    </p>
    <p>
      يقع الأمر بيد وكيل النيابة <b>دي فيلفور</b>، فيكتشف أن القضية تمسّ أباه
      وتهدّد مستقبله هو. فيختار أن يحمي نفسه: يُلقي بالشاب البريء في زنزانة
      بقلعة <b>إيف</b> وسط البحر، بلا محاكمة، وينسى الناسُ أمره.
    </p>

    <div class="story-gate">
      <button id="story-more" type="button">اكشف بقية القصة (فيها حرق للأحداث)</button>
    </div>

    <div id="story-rest" hidden>
      <h3>ما يحدث بعد ذلك</h3>
      <p>
        في السجن يلتقي دانتيس بسجين عجوز عالِم هو <b>الأب فاريا</b>. يعلّمه
        اللغات والتاريخ والعلوم حتى يصير رجلًا آخر، ويساعده على استنتاج من
        دبّر مكيدته ولماذا. ويكشف له قبل موته سرّ كنز عظيم مخبّأ في جزيرة
        صغيرة اسمها <b>مونتي كريستو</b>.
      </p>
      <p>
        بعد أربعة عشر عامًا يهرب دانتيس من القلعة بحيلة، ويجد الكنز فعلًا،
        فيعود إلى العالم رجلًا فاحش الثراء غامض الهوية يسمّي نفسه
        <b>كونت مونتي كريستو</b>. لا أحد يعرف أنه ذلك البحّار الذي دُفن حيًّا.
      </p>
      <p>
        يقضي سنوات يقترب من الثلاثة الذين حطّموا حياته — وقد صار كل منهم ذا
        جاه ومال — ثم ينزل بكل واحد عقابًا مصنوعًا على مقاس جريمته: يضرب
        الطامع في ماله، وصاحب الشرف المزيّف في شرفه، والقاضي في السرّ الذي
        أخفاه.
      </p>
      <h3>الخاتمة والمغزى</h3>
      <p>
        لكن الانتقام لا يبقى نظيفًا. تمتدّ آثاره إلى أبرياء لا ذنب لهم، فيتوقف
        الكونت ويسأل نفسه: هل كان يقيم العدل أم ينصّب نفسه مكان القدر؟ تنتهي
        الرواية وقد تعلّم أن الجزاء ليس ملكه وحده، وأن ما يبقى للإنسان في
        النهاية هو <b>الانتظار والأمل</b>.
      </p>
      <p class="story-themes">
        <b>موضوعاتها:</b> العدالة والانتقام · الظلم والصبر · القدر والعناية
        الإلهية · الهوية والتنكّر · ما يفعله المال بصاحبه.
      </p>
    </div>
  </div>
</div>
"""


def page_shell(title: str, body: str, extra_head: str = "") -> str:
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{html.escape(title)}</title>
<link rel="stylesheet" href="style.css">
{extra_head}
</head>
<body>
{body}
</body>
</html>
"""


def build_chapter_page(chapter: Chapter, chapters: List[Chapter], lexicon: Dict,
                       known: set, output_dir: str, status: str = "weak",
                       percent: float = 0.0) -> int:
    subset = chapter_lexicon(chapter, lexicon, known)
    # Shipped as a script rather than fetched JSON so the pages also work when
    # opened straight from the filesystem, where fetch() is blocked.
    with open(os.path.join(output_dir, f"{chapter.slug}.js"), "w", encoding="utf-8") as f:
        f.write("window.CHAPTER_DICT=")
        json.dump(subset, f, ensure_ascii=False, separators=(",", ":"))
        f.write(";")

    prev_ch = chapters[chapter.index - 1] if chapter.index > 0 else None
    next_ch = chapters[chapter.index + 1] if chapter.index + 1 < len(chapters) else None

    def nav(position: str) -> str:
        left = (f'<a class="nav-btn" href="{prev_ch.slug}.html">&larr; Previous</a>'
                if prev_ch else '<span class="nav-btn disabled">&larr; Previous</span>')
        right = (f'<a class="nav-btn" href="{next_ch.slug}.html">Next &rarr;</a>'
                 if next_ch else '<span class="nav-btn disabled">Next &rarr;</span>')
        return (f'<nav class="chapter-nav {position}">{left}'
                f'<a class="nav-btn" href="index.html">Contents</a>{right}</nav>')

    paragraphs = "\n".join(render_paragraph(p, known) for p in chapter.paragraphs)
    progress = f"{chapter.index + 1} / {len(chapters)}"
    dot = (f'<span class="dot dot-{status}" title="{STATUS_LABEL[status]} — '
           f'{percent:.0f}%"></span>')

    body = f"""<div id="scroll-bar"></div>
<header class="page-head">
  <a class="brand" href="index.html">
    <span class="brand-mark">MC</span>
    <span class="brand-text">The Count of Monte Cristo</span>
  </a>
  <div class="head-tools">
    <span class="progress">{progress}</span>
    <button id="theme-toggle" type="button" title="Toggle theme" aria-label="Toggle theme">◐</button>
  </div>
</header>
<main class="reader">
  {nav('top')}
  <div class="chapter-head">
    <div class="chapter-status">{dot}<span>{STATUS_LABEL[status]} · {percent:.0f}%</span></div>
    <h1 class="chapter-title">{html.escape(chapter.title)}</h1>
    <p class="hint">اضغط على أي كلمة لعرض ترجمتها بالعربية</p>
  </div>
  <article id="chapter-body">
{paragraphs}
  </article>
  {nav('bottom')}
</main>
<div id="tip" role="dialog" aria-live="polite"></div>
<script src="{chapter.slug}.js"></script>
<script src="reader.js"></script>
"""
    path = os.path.join(output_dir, f"{chapter.slug}.html")
    with open(path, "w", encoding="utf-8") as f:
        f.write(page_shell(chapter.title, body))
    return len(subset)


def build_index_page(chapters: List[Chapter], output_dir: str, coverage: float,
                     statuses: Dict[int, tuple]) -> None:
    items = []
    current_volume = None
    for chapter in chapters:
        if chapter.volume != current_volume:
            current_volume = chapter.volume
            if current_volume:
                items.append(
                    f'<li class="volume-row"><span>VOLUME {html.escape(current_volume)}</span></li>'
                )
        status, percent = statuses[chapter.index]
        items.append(
            f'<li><a href="{chapter.slug}.html" class="ch-row ch-{status}">'
            f'<span class="dot dot-{status}" title="{STATUS_LABEL[status]}"></span>'
            f'<span class="ch-num">{chapter.number}</span>'
            f'<span class="ch-name">{html.escape(chapter.title.split(". ", 1)[-1])}</span>'
            f'<span class="ch-pct">{percent:.0f}%</span>'
            f'<span class="ch-words">{chapter.word_count():,}</span></a></li>'
        )

    done = sum(1 for s, _ in statuses.values() if s == "done")
    partial = sum(1 for s, _ in statuses.values() if s == "partial")
    weak = sum(1 for s, _ in statuses.values() if s == "weak")
    remaining = len(chapters) - done
    total_words = sum(c.word_count() for c in chapters)
    done_pct = 100 * done / len(chapters)

    body = f"""<header class="page-head">
  <a class="brand" href="index.html">
    <span class="brand-mark">MC</span>
    <span class="brand-text">The Count of Monte Cristo</span>
  </a>
  <div class="head-tools">
    <button id="theme-toggle" type="button" title="Toggle theme" aria-label="Toggle theme">◐</button>
  </div>
</header>
<main class="reader">
  <div class="hero">
    <p class="eyebrow">Alexandre Dumas · 1844</p>
    <h1 class="book-title">The Count of<br>Monte Cristo</h1>
    <p class="hint">قارئ تفاعلي — اضغط على أي كلمة أثناء القراءة لتظهر ترجمتها ومعناها بالعربية</p>
    <div class="hero-actions">
      <a class="cta" href="{chapters[0].slug}.html">ابدأ القراءة &larr;</a>
      <button class="cta cta-ghost" id="story-btn" type="button">القصة باختصار</button>
    </div>
  </div>

  <section class="panel">
    <div class="panel-head">
      <h2>حالة الترجمة</h2>
      <span class="panel-note">{done} من {len(chapters)} فصلًا مكتملة</span>
    </div>
    <div class="bar" role="img" aria-label="نسبة الفصول المكتملة {done_pct:.0f}%">
      <span class="bar-fill" style="width:{done_pct:.2f}%"></span>
    </div>
    <div class="counters">
      <div class="counter c-done">
        <span class="dot dot-done"></span>
        <strong>{done}</strong>
        <span class="counter-label">فصل مكتمل</span>
      </div>
      <div class="counter c-remaining">
        <strong>{remaining}</strong>
        <span class="counter-label">فصل متبقٍ</span>
      </div>
      <div class="counter c-partial">
        <span class="dot dot-partial"></span>
        <strong>{partial}</strong>
        <span class="counter-label">ترجمة جزئية</span>
      </div>
      <div class="counter c-weak">
        <span class="dot dot-weak"></span>
        <strong>{weak}</strong>
        <span class="counter-label">يحتاج مراجعة</span>
      </div>
    </div>
  </section>

  <div class="stats">
    <div><strong>{len(chapters)}</strong><span>فصل</span></div>
    <div><strong>{total_words:,}</strong><span>كلمة</span></div>
    <div><strong>{coverage:.0f}%</strong><span>تغطية القاموس</span></div>
  </div>

  <div class="legend">
    <span><i class="dot dot-done"></i> مترجم بالكامل</span>
    <span><i class="dot dot-partial"></i> ترجمة جزئية (90%+)</span>
    <span><i class="dot dot-weak"></i> يحتاج مراجعة</span>
  </div>

  <ol class="toc">
    {''.join(items)}
  </ol>
  <p class="source">Source text: Project Gutenberg (public domain)</p>
</main>
{STORY_MODAL}
"""
    with open(os.path.join(output_dir, "index.html"), "w", encoding="utf-8") as f:
        f.write(page_shell("The Count of Monte Cristo", body,
                           '<script src="reader.js" defer></script>'))


STYLE = """
:root {
  --bg: #f5f2ea; --bg-tint: #efeadd; --fg: #26241f; --muted: #6f6a5e;
  --rule: #ddd5c3; --card: #fffdf8; --accent: #8b4513; --mark: #a8761b;
  --hover: #ece3cd; --shadow: 0 10px 30px rgba(60,45,20,.10);
  --ok: #2f8f4e; --ok-glow: rgba(47,143,78,.55);
  --warn: #c99215; --bad: #c0453b;
}
[data-theme="dark"] {
  --bg: #141416; --bg-tint: #1b1b1f; --fg: #e8e4db; --muted: #9a958a;
  --rule: #32313a; --card: #202026; --accent: #dda65b; --mark: #d9a05b;
  --hover: #2c2b33; --shadow: 0 10px 30px rgba(0,0,0,.5);
  --ok: #4ad07a; --ok-glow: rgba(74,208,122,.55);
  --warn: #e0b344; --bad: #e8695e;
}
* { box-sizing: border-box; }
body {
  margin: 0; background: var(--bg); color: var(--fg);
  font-family: Georgia, 'Times New Roman', serif; line-height: 1.85;
  -webkit-text-size-adjust: 100%;
}
#scroll-bar {
  position: fixed; top: 0; left: 0; height: 2px; width: 0;
  background: var(--mark); z-index: 40; transition: width .08s linear;
}
.page-head {
  position: sticky; top: 0; z-index: 20; display: flex; align-items: center;
  justify-content: space-between; gap: 16px; padding: 11px 22px;
  background: color-mix(in srgb, var(--bg) 86%, transparent);
  backdrop-filter: blur(10px); border-bottom: 1px solid var(--rule);
}
.brand {
  display: flex; align-items: center; gap: 10px; color: var(--fg);
  text-decoration: none; font-size: 14.5px; letter-spacing: .01em;
}
.brand-mark {
  display: grid; place-items: center; width: 26px; height: 26px; flex: none;
  border: 1px solid var(--rule); border-radius: 6px; background: var(--card);
  font-family: 'Segoe UI', Tahoma, sans-serif; font-size: 10.5px;
  letter-spacing: .06em; color: var(--accent);
}
.brand:hover .brand-mark { border-color: var(--accent); }
.head-tools { display: flex; align-items: center; gap: 14px; }
.progress { color: var(--muted); font-size: 13px; font-variant-numeric: tabular-nums; }
#theme-toggle {
  background: none; border: 1px solid var(--rule); color: var(--fg);
  border-radius: 6px; width: 32px; height: 32px; cursor: pointer; font-size: 15px;
}
#theme-toggle:hover { background: var(--hover); }
.reader { max-width: 760px; margin: 0 auto; padding: 30px 20px 80px; }

.hero { text-align: center; padding: 30px 0 42px; border-bottom: 1px solid var(--rule); }
.eyebrow {
  font-family: 'Segoe UI', Tahoma, sans-serif; font-size: 12px;
  letter-spacing: .22em; text-transform: uppercase; color: var(--muted); margin: 0 0 14px;
}
.book-title {
  font-size: clamp(2.1em, 7vw, 3.1em); line-height: 1.12; margin: 0 0 18px;
  letter-spacing: -.015em;
}
.cta {
  display: inline-block; margin-top: 8px; padding: 11px 26px; border-radius: 999px;
  background: var(--accent); color: #fff; text-decoration: none;
  font-family: 'Segoe UI', Tahoma, sans-serif; font-size: 14px;
  box-shadow: var(--shadow); transition: transform .15s, filter .15s;
}
.cta:hover { transform: translateY(-1px); filter: brightness(1.08); }
.hero-actions {
  display: flex; flex-wrap: wrap; gap: 10px; justify-content: center; margin-top: 8px;
}
.cta-ghost {
  background: var(--card); color: var(--fg); border: 1px solid var(--rule);
  cursor: pointer; box-shadow: none; direction: rtl;
}
.cta-ghost:hover { background: var(--hover); filter: none; }

/* Story summary dialog ------------------------------------------------- */
#story-overlay {
  position: fixed; inset: 0; z-index: 60; display: grid; place-items: center;
  padding: 20px; background: rgba(20,16,10,.55); backdrop-filter: blur(3px);
}
#story-overlay[hidden] { display: none; }
#story-card {
  position: relative; max-width: 620px; width: 100%; max-height: 86vh;
  overflow-y: auto; background: var(--card); border: 1px solid var(--rule);
  border-radius: 16px; box-shadow: var(--shadow); padding: 30px 30px 26px;
  direction: rtl; text-align: right;
  font-family: 'Segoe UI', Tahoma, Geneva, sans-serif; line-height: 1.95;
  animation: rise .18s ease-out;
}
@keyframes rise { from { opacity: 0; transform: translateY(10px); } }
@media (prefers-reduced-motion: reduce) { #story-card { animation: none; } }
#story-close {
  position: absolute; top: 12px; left: 14px; width: 32px; height: 32px;
  border: 1px solid var(--rule); border-radius: 8px; background: var(--bg-tint);
  color: var(--muted); font-size: 20px; line-height: 1; cursor: pointer;
}
#story-close:hover { background: var(--hover); color: var(--fg); }
.story-eyebrow {
  font-size: 11.5px; letter-spacing: .16em; color: var(--muted);
  margin: 0 0 6px; text-transform: uppercase;
}
#story-card h2 {
  font-family: Georgia, serif; font-size: 1.5em; margin: 0 0 18px;
  padding-bottom: 14px; border-bottom: 1px solid var(--rule);
}
#story-card h3 {
  font-family: Georgia, serif; font-size: 1.03em; color: var(--accent);
  margin: 22px 0 8px;
}
#story-card p { margin: 0 0 13px; font-size: 15px; }
#story-card b { color: var(--mark); font-weight: 600; }
.story-gate { margin: 22px 0 4px; text-align: center; }
#story-more {
  padding: 10px 20px; border-radius: 999px; cursor: pointer;
  border: 1px dashed var(--rule); background: var(--bg-tint); color: var(--muted);
  font-family: inherit; font-size: 13px;
}
#story-more:hover { background: var(--hover); color: var(--fg); border-style: solid; }
.story-themes {
  margin-top: 18px; padding-top: 14px; border-top: 1px solid var(--rule);
  font-size: 13.5px; color: var(--muted);
}
@media (max-width: 620px) { #story-card { padding: 26px 18px 20px; } }

.chapter-head { text-align: center; margin: 6px 0 34px; }
.chapter-status {
  display: inline-flex; align-items: center; gap: 7px; direction: rtl;
  font-family: 'Segoe UI', Tahoma, sans-serif; font-size: 12px; color: var(--muted);
  border: 1px solid var(--rule); border-radius: 999px; padding: 3px 12px;
  background: var(--card); margin-bottom: 14px;
}
.chapter-title {
  font-size: clamp(1.35em, 4.5vw, 1.75em); margin: 0 0 10px;
  padding-bottom: 16px; border-bottom: 2px solid var(--rule);
}
.hint {
  text-align: center; color: var(--muted); font-size: 14px; direction: rtl;
  font-family: 'Segoe UI', Tahoma, sans-serif; margin: 0 0 4px; line-height: 1.7;
}

/* Status markers ------------------------------------------------------- */
.dot {
  display: inline-block; width: 9px; height: 9px; border-radius: 50%;
  flex: none; position: relative;
}
.dot-done {
  background: var(--ok);
  box-shadow: 0 0 0 0 var(--ok-glow), 0 0 9px 1px var(--ok-glow);
  animation: pulse 2.4s ease-out infinite;
}
.dot-partial { background: var(--warn); box-shadow: 0 0 6px 0 rgba(201,146,21,.45); }
.dot-weak    { background: var(--bad);  box-shadow: 0 0 6px 0 rgba(192,69,59,.4); }
@keyframes pulse {
  0%   { box-shadow: 0 0 0 0 var(--ok-glow), 0 0 9px 1px var(--ok-glow); }
  70%  { box-shadow: 0 0 0 7px rgba(47,143,78,0), 0 0 9px 1px var(--ok-glow); }
  100% { box-shadow: 0 0 0 0 rgba(47,143,78,0), 0 0 9px 1px var(--ok-glow); }
}
@media (prefers-reduced-motion: reduce) { .dot-done { animation: none; } }

/* Progress panel ------------------------------------------------------- */
.panel {
  margin: 34px 0 26px; padding: 22px; border: 1px solid var(--rule);
  border-radius: 14px; background: var(--card); direction: rtl;
  font-family: 'Segoe UI', Tahoma, sans-serif;
}
.panel-head {
  display: flex; align-items: baseline; justify-content: space-between;
  gap: 12px; margin-bottom: 14px; flex-wrap: wrap;
}
.panel-head h2 { font-size: 16px; margin: 0; font-family: Georgia, serif; }
.panel-note { font-size: 12.5px; color: var(--muted); }
.bar {
  height: 8px; border-radius: 999px; background: var(--bg-tint);
  overflow: hidden; border: 1px solid var(--rule);
}
.bar-fill {
  display: block; height: 100%; border-radius: 999px;
  background: linear-gradient(90deg, var(--ok), color-mix(in srgb, var(--ok) 60%, var(--warn)));
  box-shadow: 0 0 10px var(--ok-glow);
}
.counters {
  display: grid; grid-template-columns: repeat(4, 1fr); gap: 10px; margin-top: 18px;
}
.counter {
  display: flex; flex-direction: column; align-items: center; gap: 3px;
  padding: 12px 6px; border: 1px solid var(--rule); border-radius: 10px;
  background: var(--bg-tint);
}
.counter strong { font-size: 1.45em; font-family: Georgia, serif; }
.c-done strong { color: var(--ok); }
.c-partial strong { color: var(--warn); }
.c-weak strong { color: var(--bad); }
.counter-label { font-size: 11.5px; color: var(--muted); text-align: center; }

.legend {
  display: flex; flex-wrap: wrap; justify-content: center; gap: 8px 18px;
  direction: rtl; font-family: 'Segoe UI', Tahoma, sans-serif;
  font-size: 12px; color: var(--muted); margin: 28px 0 14px;
}
.legend span { display: inline-flex; align-items: center; gap: 6px; }
article p { margin: 0 0 1.45em; text-align: justify; hyphens: auto; }
w { cursor: pointer; border-radius: 3px; transition: background .12s; }
w:hover { background: var(--hover); }
w.active { background: var(--mark); color: #fff; }
.chapter-nav { display: flex; justify-content: space-between; gap: 10px; margin: 22px 0; }
.chapter-nav.bottom { margin-top: 48px; }
.nav-btn {
  flex: 1; text-align: center; padding: 9px 12px; border: 1px solid var(--rule);
  border-radius: 8px; text-decoration: none; color: var(--fg);
  font-family: 'Segoe UI', Tahoma, sans-serif; font-size: 13.5px; background: var(--card);
}
.nav-btn:hover { background: var(--hover); }
.nav-btn.disabled { opacity: .35; }
.stats {
  display: flex; justify-content: center; gap: 14px; margin: 0 0 36px;
  direction: rtl; font-family: 'Segoe UI', Tahoma, sans-serif;
}
.stats div {
  flex: 1; max-width: 150px; text-align: center; padding: 14px 8px;
  border: 1px solid var(--rule); border-radius: 10px; background: var(--card);
}
.stats strong { display: block; font-size: 1.5em; color: var(--accent); }
.stats span { font-size: 12.5px; color: var(--muted); }
.toc { list-style: none; padding: 0; margin: 0; }
.toc li.volume-row {
  display: flex; align-items: center; gap: 12px;
  margin: 32px 0 8px; color: var(--muted); font-size: 11.5px;
  letter-spacing: .2em; font-family: 'Segoe UI', Tahoma, sans-serif;
}
.toc li.volume-row::after {
  content: ""; flex: 1; height: 1px; background: var(--rule);
}
.ch-row {
  display: flex; align-items: center; gap: 12px; padding: 10px 12px;
  text-decoration: none; color: var(--fg); border-radius: 9px;
  border: 1px solid transparent; transition: background .12s, border-color .12s;
}
.ch-row:hover { background: var(--hover); border-color: var(--rule); }
.ch-num {
  min-width: 2.1em; color: var(--muted); font-variant-numeric: tabular-nums;
  font-size: 12.5px; text-align: right;
}
.ch-name { flex: 1; min-width: 0; }
.ch-pct {
  font-size: 11.5px; color: var(--muted); font-variant-numeric: tabular-nums;
  font-family: 'Segoe UI', Tahoma, sans-serif; min-width: 3.2em; text-align: right;
}
.ch-done .ch-pct { color: var(--ok); }
.ch-words {
  color: var(--muted); font-size: 11.5px; font-family: 'Segoe UI', Tahoma, sans-serif;
  min-width: 3.6em; text-align: right; opacity: .75;
}
.source { text-align: center; color: var(--muted); font-size: 12.5px; margin-top: 48px; }
#tip {
  display: none; position: absolute; z-index: 50; max-width: 320px;
  background: var(--card); border: 1px solid var(--rule); border-radius: 10px;
  box-shadow: var(--shadow); padding: 13px 15px; direction: rtl; text-align: right;
  font-family: 'Segoe UI', Tahoma, Geneva, sans-serif; line-height: 1.7;
}
#tip .tip-word {
  direction: ltr; text-align: left; font-family: Georgia, serif; font-size: 15px;
  font-weight: bold; color: var(--accent); text-transform: capitalize;
}
#tip .tip-pos {
  display: inline-block; font-size: 11.5px; color: var(--muted);
  background: var(--hover); border-radius: 4px; padding: 1px 7px; margin: 5px 0;
}
#tip .tip-tr { font-size: 19px; font-weight: 600; color: var(--mark); margin: 3px 0; }
#tip .tip-def { font-size: 13px; color: var(--fg); opacity: .82; margin-top: 5px; }
#tip .tip-none { font-size: 13px; color: var(--muted); }
#tip .tip-flag {
  margin-top: 8px; padding-top: 6px; border-top: 1px dashed var(--rule);
  font-size: 11px; color: var(--muted); opacity: .8;
}
w.unverified { border-bottom: 1px dotted var(--rule); }
@media (max-width: 620px) {
  .reader { padding: 20px 15px 64px; }
  body { line-height: 1.8; font-size: 17px; }
  .stats { flex-wrap: wrap; }
  #tip { max-width: calc(100vw - 30px); }
  .counters { grid-template-columns: repeat(2, 1fr); }
  .panel { padding: 18px 15px; }
  .brand-text { display: none; }
  .ch-words { display: none; }
  .hero { padding: 18px 0 32px; }
}
"""

READER_JS = """
(function () {
  var KEY = "mc-theme";
  var saved = localStorage.getItem(KEY);
  if (saved) document.documentElement.setAttribute("data-theme", saved);
  else if (window.matchMedia("(prefers-color-scheme: dark)").matches)
    document.documentElement.setAttribute("data-theme", "dark");

  document.addEventListener("DOMContentLoaded", function () {
    var toggle = document.getElementById("theme-toggle");
    if (toggle) toggle.addEventListener("click", function () {
      var next = document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark";
      document.documentElement.setAttribute("data-theme", next);
      localStorage.setItem(KEY, next);
    });

    var storyBtn = document.getElementById("story-btn");
    var overlay = document.getElementById("story-overlay");
    if (storyBtn && overlay) {
      var closeBtn = document.getElementById("story-close");
      var moreBtn = document.getElementById("story-more");
      var rest = document.getElementById("story-rest");

      var openStory = function () {
        overlay.hidden = false;
        document.body.style.overflow = "hidden";
        if (closeBtn) closeBtn.focus();
      };
      var closeStory = function () {
        overlay.hidden = true;
        document.body.style.overflow = "";
        storyBtn.focus();
      };

      storyBtn.addEventListener("click", openStory);
      if (closeBtn) closeBtn.addEventListener("click", closeStory);
      overlay.addEventListener("click", function (e) {
        if (e.target === overlay) closeStory();
      });
      document.addEventListener("keydown", function (e) {
        if (e.key === "Escape" && !overlay.hidden) closeStory();
      });
      if (moreBtn && rest) {
        moreBtn.addEventListener("click", function () {
          rest.hidden = false;
          moreBtn.parentNode.removeChild(moreBtn);
        });
      }
    }

    var bar = document.getElementById("scroll-bar");
    if (bar) {
      var track = function () {
        var h = document.documentElement.scrollHeight - window.innerHeight;
        bar.style.width = (h > 0 ? (window.scrollY / h) * 100 : 0) + "%";
      };
      window.addEventListener("scroll", track, { passive: true });
      window.addEventListener("resize", track);
      track();
    }

    var body = document.getElementById("chapter-body");
    var tip = document.getElementById("tip");
    if (!body || !tip) return;

    var dict = window.CHAPTER_DICT || {}, active = null;

    function place(el) {
      var r = el.getBoundingClientRect();
      tip.style.display = "block";
      var w = tip.offsetWidth, h = tip.offsetHeight;
      var left = r.left + window.scrollX;
      if (left + w > window.innerWidth - 12) left = window.innerWidth - w - 12;
      if (left < 12) left = 12;
      var top = r.bottom + window.scrollY + 8;
      if (r.bottom + h + 20 > window.innerHeight) {
        var above = r.top + window.scrollY - h - 8;
        if (above > window.scrollY) top = above;
      }
      tip.style.left = left + "px";
      tip.style.top = top + "px";
    }

    function hide() {
      tip.style.display = "none";
      if (active) { active.classList.remove("active"); active = null; }
    }

    body.addEventListener("click", function (e) {
      var el = e.target.closest("w");
      if (!el) return;
      e.stopPropagation();
      if (active === el) { hide(); return; }
      if (active) active.classList.remove("active");
      active = el;
      el.classList.add("active");

      var info = dict[el.dataset.k];
      var html = '<div class="tip-word">' + el.textContent + "</div>";
      if (!info) {
        html += '<div class="tip-none">لا توجد ترجمة لهذه الكلمة</div>';
      } else {
        if (info.p) html += '<div class="tip-pos">' + info.p + "</div>";
        if (info.t) html += '<div class="tip-tr">' + info.t + "</div>";
        if (info.d) html += '<div class="tip-def">' + info.d + "</div>";
        if (!info.v) html += '<div class="tip-flag">مدخل غير مراجَع</div>';
      }
      tip.innerHTML = html;
      place(el);
    });

    document.addEventListener("click", hide);
    document.addEventListener("keydown", function (e) { if (e.key === "Escape") hide(); });
    window.addEventListener("resize", hide);
  });
})();
"""


def build(output_dir: str = OUTPUT_DIR, clean: bool = True) -> None:
    chapters = book_parser.parse_chapters()

    if not os.path.exists(LEXICON_PATH):
        raise FileNotFoundError(
            f"{LEXICON_PATH} is missing. Run: python dict_builder.py --merge-only"
        )
    with open(LEXICON_PATH, "r", encoding="utf-8") as f:
        lexicon = json.load(f)

    # Re-applied here as well so a build always reflects the latest hand-written
    # entries, even if dict_builder has not been re-run since they were added.
    curated_count = dict_builder.apply_curated(lexicon)
    logger.info("Applied %d curated entries.", curated_count)

    known = {
        key for key, entry in lexicon.items()
        if has_arabic(entry.get("translation", "")) or entry.get("definition")
    }
    logger.info("Lexicon holds %d usable entries.", len(known))

    if clean and os.path.isdir(output_dir):
        shutil.rmtree(output_dir)
    os.makedirs(output_dir, exist_ok=True)

    with open(os.path.join(output_dir, "style.css"), "w", encoding="utf-8") as f:
        f.write(STYLE.strip() + "\n")
    with open(os.path.join(output_dir, "reader.js"), "w", encoding="utf-8") as f:
        f.write(READER_JS.strip() + "\n")

    vocabulary = book_parser.collect_vocabulary(chapters)
    covered = sum(count for key, count in vocabulary.items() if key in known)
    coverage = 100 * covered / sum(vocabulary.values())

    curated = set(dict_builder.load_curated())
    statuses = {
        chapter.index: coverage_status(chapter_coverage(chapter, curated))
        for chapter in chapters
    }

    for chapter in chapters:
        status, percent = statuses[chapter.index]
        entries = build_chapter_page(chapter, chapters, lexicon, known, output_dir,
                                     status, percent)
        logger.debug("%s: %d dictionary entries", chapter.slug, entries)

    build_index_page(chapters, output_dir, coverage, statuses)

    done = sum(1 for s, _ in statuses.values() if s == "done")
    partial = sum(1 for s, _ in statuses.values() if s == "partial")
    logger.info("Chapter status: %d done, %d partial, %d needs review",
                done, partial, len(chapters) - done - partial)

    total = sum(
        os.path.getsize(os.path.join(output_dir, name)) for name in os.listdir(output_dir)
    )
    biggest = max(
        os.path.getsize(os.path.join(output_dir, f"{c.slug}.html")) for c in chapters
    )
    logger.info("Built %d chapter pages in %s/", len(chapters), output_dir)
    logger.info("Token coverage: %.1f%% of running words are clickable.", coverage)
    logger.info("Largest page: %.0f KB | whole site: %.1f MB", biggest / 1024, total / 1048576)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Build the interactive reader.")
    parser.add_argument("--output", default=OUTPUT_DIR)
    parser.add_argument("--no-clean", action="store_true")
    args = parser.parse_args()
    build(args.output, clean=not args.no_clean)
