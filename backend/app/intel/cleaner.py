from __future__ import annotations

import hashlib
import html
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser

from app.intel.adapter import RawIntelItem, normalize_ashare_query

try:
    from bs4 import BeautifulSoup  # type: ignore

    _HAS_BS4 = True
except ImportError:
    _HAS_BS4 = False

CN_TZ = timezone(timedelta(hours=8))

# Common Chinese financial news noise / boilerplate templates
NOISE_PATTERNS: list[str] = [
    r"[（(]\s*文章来源\s*[:：][^）)]+[）)]",
    r"[（(]\s*来源\s*[:：][^）)]+[）)]",
    r"【?\s*免责声明\s*】?[:：]?.*$",
    r"免责声明\s*[:：].*$",
    r"风险提示\s*[:：].*$",
    r"点击查看原文.*$",
    r"责任编辑\s*[:：]\s*\S+",
    r"原标题\s*[:：]\s*",
]


class _BlockHTMLStripper(HTMLParser):
    """Stdlib fallback HTML text extractor when beautifulsoup4 is not installed."""

    _BLOCK_TAGS = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4"}

    def __init__(self) -> None:
        super().__init__()
        self._parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() == "br":
            self._parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() in self._BLOCK_TAGS:
            self._parts.append("\n")

    def handle_data(self, data: str) -> None:
        self._parts.append(data)

    def get_text(self) -> str:
        return "".join(self._parts)


def strip_html(raw: str, preserve_blocks: bool = True) -> str:
    if not raw:
        return ""
    if _HAS_BS4:
        soup = BeautifulSoup(raw, "html.parser")
        for tag in soup(["script", "style"]):
            tag.decompose()
        sep = "\n" if preserve_blocks else ""
        text = soup.get_text(separator=sep)
    else:
        if preserve_blocks:
            parser = _BlockHTMLStripper()
            parser.feed(raw)
            text = parser.get_text()
        else:
            text = re.sub(r"<[^>]+>", "", raw)
    return html.unescape(text)


def clean_title(raw_title: str) -> str:
    """Remove highlight tags like <em>600519</em> and collapse spaces in title."""
    text = strip_html(raw_title or "", preserve_blocks=False)
    text = re.sub(r"[\r\n\t\u3000]+", " ", text)
    text = re.sub(r" {2,}", " ", text)
    return text.strip()


def clean_text(raw: str) -> str:
    """
    Strip HTML tags, remove financial disclaimer/source boilerplate,
    and normalize full-width spaces and redundant blank lines.
    """
    text = strip_html(raw or "", preserve_blocks=True)
    text = text.replace("\r\n", "\n").replace("\r", "\n")

    for pat in NOISE_PATTERNS:
        text = re.sub(pat, "", text, flags=re.S)

    # Collapse horizontal spaces & full-width ideographic spaces (\u3000)
    lines = []
    for line in text.split("\n"):
        cleaned_line = re.sub(r"[ \t\u3000\u00a0]+", " ", line).strip()
        if cleaned_line:
            lines.append(cleaned_line)

    result = "\n".join(lines)
    result = re.sub(r"\n{2,}", "\n", result)
    return result.strip()


def normalize_pub_time(raw_time: str) -> str:
    """
    Normalize published_at while preserving second-level precision when present
    (so '15:00:59' is never truncated to '15:00' and never leaks past a 15:00 cutoff).
    Never fabricates current time for missing timestamps (returns '' so aligner rejects it).
    """
    s = (raw_time or "").strip()
    if not s:
        return ""

    # ISO-like with optional seconds: 2026-11-30 10:23:52 or 2026/11/30T10:23
    m = re.match(
        r"^(\d{4})[-/](\d{1,2})[-/](\d{1,2})(?:[T ](\d{1,2}):(\d{1,2})(?::(\d{1,2}))?)?",
        s,
    )
    if m:
        yyyy, mm, dd = int(m.group(1)), int(m.group(2)), int(m.group(3))
        hh = int(m.group(4)) if m.group(4) is not None else 0
        mi = int(m.group(5)) if m.group(5) is not None else 0
        sec = int(m.group(6)) if m.group(6) is not None else None
        if sec is not None and sec > 0:
            return f"{yyyy:04d}-{mm:02d}-{dd:02d} {hh:02d}:{mi:02d}:{sec:02d}"
        return f"{yyyy:04d}-{mm:02d}-{dd:02d} {hh:02d}:{mi:02d}"

    return s[:19]


def make_content_hash(stock_code: str, title_clean: str, published_at: str) -> str:
    """
    Layer-1 idempotent hash: SHA-256(stock_code | clean_title | YYYY-MM-DD).
    Never includes fetched_at so repeated runs always hash identically.
    """
    pub_day = published_at[:10] if len(published_at) >= 10 else published_at
    key = f"{stock_code.strip()}|{title_clean.strip()}|{pub_day}"
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def make_body_fingerprint(stock_code: str, clean_body: str, published_at: str) -> str:
    """
    Layer-2 near-duplicate fingerprint: strips punctuation/spaces from the first 80 chars
    of clean_content + date so syndicated reposts with tweaked headlines are deduplicated.
    """
    pub_day = published_at[:10] if len(published_at) >= 10 else published_at
    normalized_body = re.sub(r"[\W_]+", "", clean_body)[:80].lower()
    if len(normalized_body) < 20:
        return ""
    key = f"{stock_code.strip()}|{pub_day}|{normalized_body}"
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


@dataclass
class CleanedIntelItem:
    stock_code: str
    source: str
    title: str
    raw_title: str
    raw_content: str
    clean_content: str
    url: str
    media_name: str
    content_hash: str
    body_fingerprint: str
    published_at: str
    fetched_at: str


def clean_raw_item(raw: RawIntelItem, fetched_at: str | None = None) -> CleanedIntelItem:
    code = normalize_ashare_query(raw.stock_code)
    t_clean = clean_title(raw.title)
    c_clean = clean_text(raw.raw_content)
    pub_norm = normalize_pub_time(raw.published_at)
    now_str = fetched_at or datetime.now(CN_TZ).strftime("%Y-%m-%d %H:%M:%S")

    return CleanedIntelItem(
        stock_code=code,
        source=raw.source.strip(),
        title=t_clean,
        raw_title=raw.title,
        raw_content=raw.raw_content,
        clean_content=c_clean if c_clean else t_clean,
        url=raw.url.strip(),
        media_name=(raw.media_name or "").strip(),
        content_hash=make_content_hash(code, t_clean, pub_norm),
        body_fingerprint=make_body_fingerprint(code, c_clean, pub_norm),
        published_at=pub_norm,
        fetched_at=now_str,
    )
