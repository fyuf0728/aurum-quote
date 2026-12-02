from __future__ import annotations

import sqlite3
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from app.intel.cleaner import CleanedIntelItem

DEFAULT_DB_PATH = Path(__file__).resolve().parents[2] / "data" / "intel.db"


@dataclass
class IngestStats:
    query: str
    source: str
    fetched: int
    inserted: int
    skipped_hash: int
    skipped_body_dup: int

    @property
    def skipped(self) -> int:
        return self.skipped_hash + self.skipped_body_dup

    def to_dict(self) -> dict[str, Any]:
        return {
            "query": self.query,
            "source": self.source,
            "fetched": self.fetched,
            "inserted": self.inserted,
            "skipped": self.skipped,
            "skipped_hash": self.skipped_hash,
            "skipped_body_dup": self.skipped_body_dup,
        }


class IntelRepository:
    """SQLite structured storage with dual-layer idempotent deduplication."""

    def __init__(self, db_path: Path | str = DEFAULT_DB_PATH) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        return conn

    def init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS stock_intel (
                    id               INTEGER PRIMARY KEY AUTOINCREMENT,
                    stock_code       TEXT NOT NULL,
                    source           TEXT NOT NULL,
                    title            TEXT NOT NULL,
                    raw_title        TEXT NOT NULL DEFAULT '',
                    raw_content      TEXT NOT NULL,
                    clean_content    TEXT NOT NULL,
                    url              TEXT NOT NULL,
                    media_name       TEXT NOT NULL DEFAULT '',
                    content_hash     TEXT NOT NULL UNIQUE,
                    body_fingerprint TEXT NOT NULL DEFAULT '',
                    published_at     TEXT NOT NULL,
                    fetched_at       TEXT NOT NULL
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_stock_intel_code_pub ON stock_intel (stock_code, published_at DESC)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_stock_intel_body_fp ON stock_intel (stock_code, body_fingerprint)"
            )
            conn.commit()

    def save_items(self, query: str, source: str, items: list[CleanedIntelItem]) -> IngestStats:
        inserted = 0
        skipped_hash = 0
        skipped_body_dup = 0

        with self._connect() as conn:
            for item in items:
                # Layer-1 check: exact hash duplicate
                exists_hash = conn.execute(
                    "SELECT 1 FROM stock_intel WHERE content_hash = ?",
                    (item.content_hash,),
                ).fetchone()
                if exists_hash:
                    skipped_hash += 1
                    continue

                # Layer-2 check: near-duplicate syndicated body on same stock & day
                if item.body_fingerprint:
                    exists_fp = conn.execute(
                        "SELECT 1 FROM stock_intel WHERE stock_code = ? AND body_fingerprint = ?",
                        (item.stock_code, item.body_fingerprint),
                    ).fetchone()
                    if exists_fp:
                        skipped_body_dup += 1
                        continue

                cur = conn.execute(
                    """
                    INSERT OR IGNORE INTO stock_intel (
                        stock_code, source, title, raw_title,
                        raw_content, clean_content, url, media_name,
                        content_hash, body_fingerprint, published_at, fetched_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        item.stock_code,
                        item.source,
                        item.title,
                        item.raw_title,
                        item.raw_content,
                        item.clean_content,
                        item.url,
                        item.media_name,
                        item.content_hash,
                        item.body_fingerprint,
                        item.published_at,
                        item.fetched_at,
                    ),
                )
                if cur.rowcount == 1:
                    inserted += 1
                else:
                    skipped_hash += 1

            conn.commit()

        return IngestStats(
            query=query,
            source=source,
            fetched=len(items),
            inserted=inserted,
            skipped_hash=skipped_hash,
            skipped_body_dup=skipped_body_dup,
        )

    def list_items(
        self,
        query: str | None = None,
        source: str = "all",
        sort: str = "time",
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []

        if query:
            q = query.strip()
            clauses.append("(stock_code = ? OR title LIKE ? OR clean_content LIKE ?)")
            params.extend([q, f"%{q}%", f"%{q}%"])

        if source and source != "all":
            clauses.append("source = ?")
            params.append(source)

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"""
            SELECT id, stock_code, source, title, raw_title,
                   raw_content, clean_content, url, media_name,
                   content_hash, published_at, fetched_at
            FROM stock_intel
            {where_sql}
            ORDER BY published_at DESC, id DESC
            LIMIT ?
        """
        params.append(max(1, min(limit, 200)))

        with self._connect() as conn:
            rows = [dict(r) for r in conn.execute(sql, params).fetchall()]

        if sort == "hot" and query:
            kw = query.strip().lower()
            rows.sort(
                key=lambda r: (
                    (5 if kw in r["title"].lower() else 0)
                    + (2 if kw in r["clean_content"].lower() else 0)
                    + (3 if r["source"] == "cninfo_ann" else 1),
                    r["published_at"],
                ),
                reverse=True,
            )
        return rows

    def count_items(self, stock_code: str | None = None) -> int:
        with self._connect() as conn:
            if stock_code:
                row = conn.execute(
                    "SELECT COUNT(*) AS cnt FROM stock_intel WHERE stock_code = ?",
                    (stock_code.strip(),),
                ).fetchone()
            else:
                row = conn.execute("SELECT COUNT(*) AS cnt FROM stock_intel").fetchone()
            return int(row["cnt"]) if row else 0
