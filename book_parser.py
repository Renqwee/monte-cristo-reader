"""Shared parsing for the raw Gutenberg text: boilerplate removal, chapter
splitting and word tokenisation.

This replaces the duplicated logic that used to live in both cleaner.py and
build_static.py.
"""

import logging
import os
import re
from typing import Dict, List, Tuple

logger = logging.getLogger(__name__)

GUTENBERG_START = re.compile(
    r"\*\*\* START OF (?:THE|THIS) PROJECT GUTENBERG EBOOK.*?\*\*\*", re.IGNORECASE
)
GUTENBERG_END = re.compile(
    r"\*\*\* END OF (?:THE|THIS) PROJECT GUTENBERG EBOOK.*?\*\*\*", re.IGNORECASE
)

# Real chapter headings in the body are indented; the identical lines in the
# table of contents are not. That single space is what tells them apart.
BODY_HEADING = re.compile(r"(?m)^[ \t]+(Chapter\s+\d+\..*?)[ \t]*$")

VOLUME_HEADING = re.compile(r"(?m)^VOLUME\s+([A-Z]+)[ \t]*$")

# A token is a run of letters that may contain internal apostrophes or hyphens.
# Gutenberg marks italics with underscores, so those are stripped first.
WORD_RE = re.compile(r"[A-Za-zÀ-ÿ]+(?:['’\-][A-Za-zÀ-ÿ]+)*")


class Chapter:
    __slots__ = ("index", "number", "title", "volume", "paragraphs")

    def __init__(self, index: int, number: int, title: str, volume: str,
                 paragraphs: List[str]):
        self.index = index
        self.number = number
        self.title = title
        self.volume = volume
        self.paragraphs = paragraphs

    @property
    def slug(self) -> str:
        return f"chapter-{self.number:03d}"

    def word_count(self) -> int:
        return sum(len(WORD_RE.findall(p)) for p in self.paragraphs)


def strip_boilerplate(text: str) -> str:
    start = GUTENBERG_START.search(text)
    end = GUTENBERG_END.search(text)
    if start:
        text = text[start.end():]
    if end:
        text = text[: end.start()]
    return text.strip()


def _split_paragraphs(block: str) -> List[str]:
    """Gutenberg hard-wraps lines; paragraphs are separated by blank lines."""
    paragraphs = []
    for raw in re.split(r"\n[ \t]*\n", block):
        # Drop volume headings that sit between chapters.
        cleaned = VOLUME_HEADING.sub("", raw)
        cleaned = " ".join(line.strip() for line in cleaned.split("\n"))
        cleaned = re.sub(r"\s+", " ", cleaned).strip()
        if cleaned:
            paragraphs.append(cleaned)
    return paragraphs


def parse_chapters(raw_path: str = "assets/raw_book.txt") -> List[Chapter]:
    """Reads the raw book and returns its chapters in reading order."""
    if not os.path.exists(raw_path):
        raise FileNotFoundError(f"Raw book file not found at {raw_path}")

    with open(raw_path, "r", encoding="utf-8") as f:
        text = strip_boilerplate(f.read())

    headings = list(BODY_HEADING.finditer(text))
    if not headings:
        raise ValueError(
            "No indented chapter headings found — the source text layout changed."
        )
    logger.info("Found %d chapter headings in the body.", len(headings))

    volume_positions = [(m.start(), m.group(1)) for m in VOLUME_HEADING.finditer(text)]

    chapters: List[Chapter] = []
    for i, match in enumerate(headings):
        start = match.end()
        end = headings[i + 1].start() if i + 1 < len(headings) else len(text)
        title = match.group(1).strip()

        number_match = re.match(r"Chapter\s+(\d+)\.", title)
        number = int(number_match.group(1)) if number_match else i + 1

        volume = ""
        for pos, name in volume_positions:
            if pos < match.start():
                volume = name
        paragraphs = _split_paragraphs(text[start:end])
        chapters.append(Chapter(i, number, title, volume, paragraphs))

    return chapters


def normalise(token: str) -> str:
    """Reduces a surface token to the key used to look it up in the dictionary."""
    key = token.replace("_", "").replace("’", "'").lower().strip("'-")
    return key


def tokenise(paragraph: str) -> List[Tuple[str, str, bool]]:
    """Splits a paragraph into (surface, lookup_key, is_word) triples.

    Non-word runs (spaces, punctuation) come back with is_word=False so the
    renderer can stitch the paragraph back together byte for byte.
    """
    pieces: List[Tuple[str, str, bool]] = []
    cursor = 0
    for match in WORD_RE.finditer(paragraph):
        if match.start() > cursor:
            pieces.append((paragraph[cursor:match.start()], "", False))
        surface = match.group(0)
        pieces.append((surface, normalise(surface), True))
        cursor = match.end()
    if cursor < len(paragraph):
        pieces.append((paragraph[cursor:], "", False))
    return pieces


def collect_vocabulary(chapters: List[Chapter]) -> Dict[str, int]:
    """Returns every distinct lookup key in the book with its frequency."""
    counts: Dict[str, int] = {}
    for chapter in chapters:
        for paragraph in chapter.paragraphs:
            for _, key, is_word in tokenise(paragraph):
                if is_word and key:
                    counts[key] = counts.get(key, 0) + 1
    return counts


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s - %(message)s")
    chaps = parse_chapters()
    vocab = collect_vocabulary(chaps)
    print(f"Chapters: {len(chaps)}")
    print(f"Total words: {sum(c.word_count() for c in chaps):,}")
    print(f"Distinct words: {len(vocab):,}")
    print(f"First: {chaps[0].title} ({chaps[0].word_count():,} words)")
    print(f"Last:  {chaps[-1].title} ({chaps[-1].word_count():,} words)")
