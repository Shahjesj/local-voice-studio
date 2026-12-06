"""Book loading and chapter splitting (.txt / .md / .pdf / .epub)."""

import re
from dataclasses import dataclass, field
from pathlib import Path

WORDS_PER_MINUTE = 150
MAX_CHAPTER_WORDS = 2500


@dataclass
class Chapter:
    number: int
    title: str
    text: str

    @property
    def words(self) -> int:
        return len(self.text.split())

    @property
    def estimated_seconds(self) -> float:
        return self.words / WORDS_PER_MINUTE * 60.0


@dataclass
class Book:
    title: str
    author: str = "Unknown author"
    chapters: list[Chapter] = field(default_factory=list)
    source_path: str = ""

    @property
    def total_words(self) -> int:
        return sum(c.words for c in self.chapters)

    @property
    def total_seconds(self) -> float:
        return sum(c.estimated_seconds for c in self.chapters)

    def chapter(self, number: int) -> Chapter:
        for c in self.chapters:
            if c.number == number:
                return c
        raise ValueError(f"No chapter {number}")


def clean_text(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"([A-Za-z])-\n([A-Za-z])", r"\1\2", text)
    text = re.sub(r"^\s*\d{1,4}\s*$", "", text, flags=re.MULTILINE)
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = "".join(ch for ch in text if ch in ("\n", "\t") or ord(ch) >= 32)
    return "\n".join(ln.rstrip() for ln in text.split("\n")).strip()


_CHAPTER_RE = re.compile(
    r"^\s*(?:chapter|part|section|book)\s+(?:[IVXLCDM0-9]+|[A-Za-z]+)\b.*$",
    re.IGNORECASE | re.MULTILINE,
)
_MD_RE = re.compile(r"^#{1,3}\s+(.+)$", re.MULTILINE)


def _by_matches(text, matches, group):
    out = []
    for i, m in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        body = text[m.end():end].strip()
        if body:
            out.append((m.group(group).strip().strip("#").strip(), body))
    return out


def _chunk_paras(paras, limit=MAX_CHAPTER_WORDS):
    chunks, cur, words = [], [], 0
    for p in paras:
        w = len(p.split())
        if cur and words + w > limit:
            chunks.append("\n\n".join(cur))
            cur, words = [], 0
        cur.append(p)
        words += w
    if cur:
        chunks.append("\n\n".join(cur))
    return chunks


def split_chapters(text: str) -> list[Chapter]:
    text = clean_text(text)
    if not text:
        return []
    md = list(_MD_RE.finditer(text))
    ch = list(_CHAPTER_RE.finditer(text))
    if len(md) >= 2 and len(md) >= len(ch):
        parts = _by_matches(text, md, 1)
    elif ch:
        parts = _by_matches(text, ch, 0)
    else:
        paras = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
        parts = [(f"Part {i + 1}", c) for i, c in enumerate(_chunk_paras(paras))]
    chapters: list[Chapter] = []
    for title, body in parts:
        paras = [p.strip() for p in re.split(r"\n\s*\n", body) if p.strip()]
        for i, chunk in enumerate(_chunk_paras(paras)):
            t = title if i == 0 else f"{title} (continued {i + 1})"
            chapters.append(Chapter(number=len(chapters) + 1, title=t, text=chunk))
    return chapters or [Chapter(number=1, title="Chapter 1", text=text)]


def _title(path: Path) -> str:
    return path.stem.replace("_", " ").replace("-", " ").title()


def load_book(path) -> Book:
    p = Path(path)
    if not p.exists():
        raise ValueError(f"Book file not found: {path}")
    suffix = p.suffix.lower()
    if suffix in (".txt", ".md"):
        raw = p.read_text(encoding="utf-8", errors="replace")
        if suffix == ".md":
            raw = re.sub(r"!\[.*?\]\(.*?\)", "", raw)
            raw = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", raw)
            raw = re.sub(r"[*_`~]+", "", raw)
        book = Book(title=_title(p), source_path=str(p), chapters=split_chapters(raw))
    elif suffix == ".pdf":
        from pypdf import PdfReader

        reader = PdfReader(str(p))
        text = "\n".join(page.extract_text() or "" for page in reader.pages)
        title = _title(p)
        if reader.metadata and reader.metadata.title:
            title = str(reader.metadata.title)
        book = Book(title=title, source_path=str(p), chapters=split_chapters(text))
    elif suffix == ".epub":
        import ebooklib
        from bs4 import BeautifulSoup
        from ebooklib import epub

        eb = epub.read_epub(str(p))
        title, author = _title(p), "Unknown author"
        md = eb.get_metadata("DC", "title")
        if md:
            title = str(md[0][0])
        au = eb.get_metadata("DC", "creator")
        if au:
            author = str(au[0][0])
        parts = []
        for item in eb.get_items():
            if item.get_type() == ebooklib.ITEM_DOCUMENT:
                parts.append(BeautifulSoup(item.get_content(), "html.parser").get_text("\n"))
        book = Book(title=title, author=author, source_path=str(p),
                    chapters=split_chapters("\n".join(parts)))
    else:
        raise ValueError(f"Unsupported file type {suffix!r}. Use .txt, .md, .pdf or .epub.")
    if not book.chapters or book.total_words == 0:
        raise ValueError(f"No readable text found in {path}")
    return book
