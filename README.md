# Monte Cristo Reader

An English reading copy of *The Count of Monte Cristo* (Alexandre Dumas, 1844)
where clicking any word shows its Arabic translation, part of speech and a
short Arabic definition.

Every entry is written by hand. There is no machine translation anywhere in
the pipeline, and no network call at build time.

## Status

| | |
|---|---|
| Hand-written dictionary entries | **4,517** across 42 files |
| Chapters fully translated | **10 / 117** |
| Reading coverage, chapters 1–10 | **100%** |
| Reading coverage, whole book | **90%** |

"Reading coverage" is the share of running words a reader can click and get a
hand-checked entry for. It is a better measure than raw vocabulary percentage,
since a word appearing 8,000 times matters more than one appearing once.

Each chapter carries a status marker in the contents list:

- 🟢 **green, glowing** — every word hand-translated (100%)
- 🟡 **amber** — 90% or above
- 🔴 **red** — below 90%, needs work

## Running it

No server needed. Open `dist/index.html` in any browser:

```bash
xdg-open dist/index.html
```

Chapter dictionaries load through a `<script>` tag rather than `fetch`, so the
pages work straight from the filesystem. If you would rather serve it — to
read on your phone over the same network, for instance:

```bash
python3 -m http.server 8000 --directory dist
```

## Building

```bash
pip install -r requirements.txt
python dict_builder.py --chapters 10   # assemble the lexicon, report coverage
python build_site.py                   # render dist/
python dict_builder.py --check         # validate the curated files
```

## Layout

```
book_parser.py      chapter splitting and tokenisation
dict_builder.py     assembles assets/lexicon.json, validates, reports coverage
build_site.py       renders dist/ — one page per chapter plus an index
downloader.py       fetches the raw text from Project Gutenberg

assets/
  raw_book.txt      the source text
  lexicon.json      the word database — keep this, see the note below
  curated/*.json    hand-written entries, the authoritative source

dist/               the generated reader
```

**Do not delete `assets/lexicon.json`.** It is not fully regenerable: alongside
the curated entries it carries about 14,600 inherited Arabic definitions that
exist nowhere else in the repository.

## The dictionary

Entries live in `assets/curated/*.json`, keyed by lowercase word:

```json
{"still": {"pos": "Adverb", "translation": "ما زال / ساكن",
           "definition": "استمرار الحال حتى الآن، أو الهدوء وعدم الحركة"}}
```

Files apply in filename order and always outrank anything else in the lexicon,
so rebuilding can never overwrite them. Both `dict_builder.py` and
`build_site.py` apply the overlay, so adding a file and rebuilding is enough.

Valid `pos` values: `Noun`, `Verb`, `Adjective`, `Adverb`, `Article`,
`Pronoun`, `Preposition`, `Conjunction`, `Interjection`, `Number`, `Name`,
`Particle`, `Other`, `Unknown`. `dict_builder.py --check` enforces this.

### Why no machine translation

An earlier version filled the lexicon with Google Translate output. Translating
one word at a time with no view of the sentence gets concrete nouns right and
everything else wrong often enough not to trust: `on` came back as "قدماً" and
`still` as "صورة ثابتة", the sense used for a photographic still. That pass was
deleted and the dependency removed.

Curating is ordered by frequency, which pays off steeply — the 600 most common
words alone cover about three quarters of the running text.

Words not yet curated fall back to an inherited Arabic definition and show a
"مدخل غير مراجَع" note in the tooltip, so a reader can always tell a
hand-checked entry from an unverified one.

## How the pages work

Each chapter is a standalone page carrying only its own vocabulary in a sibling
`chapter-NNN.js` file, so a page weighs under 300 KB. Words the lexicon covers
are wrapped in a `<w>` element; `reader.js` handles the click, keeps the
tooltip inside the viewport, drives the reading progress bar, and remembers the
light/dark preference in `localStorage`.

## Rights

Three separate layers, none of them in conflict:

| Layer | Status |
|---|---|
| The novel (French, 1844) | Public domain — Dumas died in 1870 |
| The English translation (anonymous, 1846) | Public domain — a translation is its own work, and this one is old enough |
| The code and Arabic entries | Original work, MIT licensed — see [LICENSE](LICENSE) |

`assets/raw_book.txt` comes from [Project Gutenberg #1184](https://www.gutenberg.org/ebooks/1184)
and keeps that project's header, which their licence permits. The generated
pages in `dist/` contain only the public domain text with the header stripped.
This project is not affiliated with Project Gutenberg.
