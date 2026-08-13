"""Assembles and reports on the Arabic lexicon.

assets/lexicon.json is the database. Entries come from two places:

  assets/curated/*.json  hand-written, authoritative, tracked in git
  inherited definitions  Arabic glosses kept from the project's earlier work,
                         carried inside lexicon.json and flagged unverified

Machine translation used to fill the gaps here. It was removed: translating one
word at a time with no view of the sentence produced the wrong sense too often
to trust ("still" came back as the word for a photographic still). Everything
this module does now is local — there are no network calls.
"""

import argparse
import json
import logging
import os
import re
from typing import Dict, List, Set

import book_parser

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

LEXICON_PATH = "assets/lexicon.json"
CURATED_DIR = "assets/curated"

ARABIC_RE = re.compile(r"[؀-ۿ]")

REQUIRED_FIELDS = ("pos", "translation", "definition")

VALID_POS = {
    "Noun", "Verb", "Adjective", "Adverb", "Article", "Pronoun", "Preposition",
    "Conjunction", "Interjection", "Number", "Name", "Particle", "Other", "Unknown",
}


def has_arabic(value: str) -> bool:
    return bool(value) and bool(ARABIC_RE.search(value))


def load_curated() -> Dict[str, Dict[str, str]]:
    """Hand-written entries from assets/curated/*.json, applied in filename order."""
    curated: Dict[str, Dict[str, str]] = {}
    if not os.path.isdir(CURATED_DIR):
        return curated
    for name in sorted(os.listdir(CURATED_DIR)):
        if not name.endswith(".json"):
            continue
        path = os.path.join(CURATED_DIR, name)
        try:
            with open(path, "r", encoding="utf-8") as f:
                entries = json.load(f)
        except (json.JSONDecodeError, OSError) as exc:
            logger.error("Skipping malformed curated file %s: %s", name, exc)
            continue
        for word, entry in entries.items():
            curated[word.lower()] = entry
    return curated


def apply_curated(lexicon: Dict[str, Dict[str, str]]) -> int:
    """Overlays the hand-written entries onto the lexicon. Returns how many."""
    curated = load_curated()
    for word, entry in curated.items():
        target = lexicon.setdefault(word, {})
        target.update(entry)
        target["curated"] = True
    return len(curated)


def validate_curated() -> List[str]:
    """Checks every curated entry for missing fields and unknown parts of speech."""
    problems = []
    for name in sorted(os.listdir(CURATED_DIR)):
        if not name.endswith(".json"):
            continue
        with open(os.path.join(CURATED_DIR, name), "r", encoding="utf-8") as f:
            entries = json.load(f)
        for word, entry in entries.items():
            for field in REQUIRED_FIELDS:
                if field not in entry:
                    problems.append(f"{name}: '{word}' is missing '{field}'")
            if not has_arabic(entry.get("translation", "")):
                problems.append(f"{name}: '{word}' has no Arabic translation")
            if entry.get("pos") not in VALID_POS:
                problems.append(f"{name}: '{word}' has unknown pos '{entry.get('pos')}'")
    return problems


def base_forms(key: str) -> List[str]:
    """Fallback keys for a token that has no entry of its own."""
    forms = []
    if key.endswith("'s") or key.endswith("s'"):
        forms.append(key[:-2].rstrip("'"))
    if key.endswith("n't"):
        forms.append(key[:-3])
    if "-" in key:
        forms.extend(part for part in key.split("-") if len(part) > 2)
    return [f for f in forms if f]


def resolve_fallbacks(lexicon: Dict[str, Dict[str, str]], vocabulary: List[str]) -> int:
    """Points possessives and contractions at their base word's entry."""
    filled = 0
    for key in vocabulary:
        entry = lexicon.get(key)
        if entry and has_arabic(entry.get("translation", "")):
            continue
        for base in base_forms(key):
            source = lexicon.get(base)
            if source and has_arabic(source.get("translation", "")):
                target = lexicon.setdefault(key, {"pos": "Unknown", "translation": "", "definition": ""})
                target["translation"] = source["translation"]
                if not target.get("definition"):
                    target["definition"] = source.get("definition", "")
                if target.get("pos") in ("Unknown", "", None):
                    target["pos"] = source.get("pos", "Unknown")
                filled += 1
                break
    return filled


def save_lexicon(lexicon: Dict[str, Dict[str, str]]) -> None:
    tmp = LEXICON_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(lexicon, f, ensure_ascii=False, indent=1, sort_keys=True)
    os.replace(tmp, LEXICON_PATH)


def load_lexicon() -> Dict[str, Dict[str, str]]:
    if not os.path.exists(LEXICON_PATH):
        logger.info("No lexicon yet — starting from the curated entries alone.")
        return {}
    with open(LEXICON_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def report(lexicon: Dict, curated: Set[str], chapters, scope: str = "") -> None:
    from collections import Counter

    counts: Counter = Counter()
    for chapter in chapters:
        for paragraph in chapter.paragraphs:
            for _, key, is_word in book_parser.tokenise(paragraph):
                if is_word and key:
                    counts[key] += 1

    total = sum(counts.values())
    vocabulary = set(counts)
    done = vocabulary & curated
    remaining = vocabulary - curated

    curated_tokens = sum(counts[w] for w in done)
    usable_tokens = sum(
        c for w, c in counts.items() if w in curated or lexicon.get(w, {}).get("definition")
    )

    logger.info("%s%d chapters | %s running words | %s distinct",
                f"[{scope}] " if scope else "", len(chapters), f"{total:,}", f"{len(vocabulary):,}")
    logger.info("  curated:   %s words (%.1f%% of vocabulary)", f"{len(done):,}",
                100 * len(done) / len(vocabulary))
    logger.info("  reading coverage: %.1f%% curated | %.1f%% shows something",
                100 * curated_tokens / total, 100 * usable_tokens / total)

    for low, high, label in ((3, 10 ** 9, "3+ times"), (2, 2, "twice"), (1, 1, "once")):
        words = [w for w in remaining if low <= counts[w] <= high]
        if words:
            logger.info("  still missing, %-8s %s words (%.1f%% of text)", label,
                        f"{len(words):,}", 100 * sum(counts[w] for w in words) / total)


def main() -> None:
    parser = argparse.ArgumentParser(description="Assemble and inspect the lexicon.")
    parser.add_argument("--chapters", type=int, default=0,
                        help="Report on the first N chapters only.")
    parser.add_argument("--check", action="store_true",
                        help="Validate the curated files and exit non-zero on problems.")
    args = parser.parse_args()

    problems = validate_curated()
    if problems:
        for problem in problems[:25]:
            logger.error(problem)
        logger.error("%d problem(s) found in the curated files.", len(problems))
        if args.check:
            raise SystemExit(1)
    else:
        logger.info("Curated files validated clean.")
    if args.check:
        return

    lexicon = load_lexicon()
    count = apply_curated(lexicon)
    logger.info("Applied %d curated entries.", count)

    chapters = book_parser.parse_chapters()
    vocabulary = sorted(book_parser.collect_vocabulary(chapters))
    filled = resolve_fallbacks(lexicon, vocabulary)
    if filled:
        logger.info("Resolved %d words via their base form.", filled)

    save_lexicon(lexicon)

    curated_keys = set(load_curated())
    if args.chapters:
        report(lexicon, curated_keys, chapters[:args.chapters], f"chapters 1-{args.chapters}")
    report(lexicon, curated_keys, chapters, "whole book")


if __name__ == "__main__":
    main()
