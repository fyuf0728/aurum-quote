from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from app.intel.cleaner import CleanedIntelItem

DEFAULT_DB_PATH = Path(__file__).resolve().parents[2] / "data" / "intel.db"
CN_TZ = timezone(timedelta(hours=8))

# Common A-share code -> aliases so title relevance matches Chinese stock names
STOCK_ALIASES: dict[str, list[str]] = {
    "600519": ["600519", "贵州茅台", "茅台"],
    "000001": ["000001", "平安银行", "平安"],
    "300750": ["300750", "宁德时代", "宁德"],
    "399001": ["399001", "深证成指", "深成指"],
    "000858": ["000858", "五粮液"],
    "601318": ["601318", "中国平安", "平安"],
    "600036": ["600036", "招商银行", "招行"],
    "002594": ["002594", "比亚迪"],
}

CATALYST_KEYWORDS: list[str] = [
    "分红", "派现", "利润分配", "业绩", "财报", "年报", "季报", "预增",
    "回购", "增持", "减持", "涨停", "跌停", "大宗交易", "融资", "主力",
    "净流入", "重大", "并购", "重组", "突破", "回应", "大客户",
]

TIER1_MEDIA: set[str] = {
    "巨潮资讯网", "证券时报", "证券时报网", "人民财讯", "央广财经",
    "21世纪经济报道", "财联社", "上海证券报", "中国证券报", "蓝鲸财经", "蓝鲸新闻",
}


def compute_hot_score(row: dict[str, Any], query: str | None = None) -> tuple[int, str]:
    """
    Compute a transparent 0-99 heat score and breakdown string combining:
      1) Title relevance to stock code/aliases (+35 max)
      2) Body mention density (+15 max)
      3) Financial event/catalyst keywords (+24 max)
      4) Freshness recency (+18 max)
      5) Source/media authority (+8 max)
    """
    title = str(row.get("title") or "")
    body = str(row.get("clean_content") or "")
    title_low = title.lower()
    body_low = body.lower()

    code = str(row.get("stock_code") or "").strip()
    aliases = list(STOCK_ALIASES.get(code, [code])) if code else []
    if query and query.strip().lower() not in [a.lower() for a in aliases]:
        aliases.append(query.strip())

    # 1. Title hit on stock code or name alias
    title_hit = any(a and a.lower() in title_low for a in aliases)
    title_pts = 35 if title_hit else 8

    # 2. Body mention count
    body_hits = sum(body_low.count(a.lower()) for a in aliases if a)
    body_pts = min(15, body_hits * 5)

    # 3. Catalyst keywords (higher weight when in title)
    cat_score = 0
    for kw in CATALYST_KEYWORDS:
        if kw in title:
            cat_score += 8
        elif kw in body:
            cat_score += 3
    cat_pts = min(24, cat_score)

    # 4. Recency decay
    pub_str = str(row.get("published_at") or "")
    recency = 4
    try:
        pub_dt = datetime.strptime(pub_str[:16], "%Y-%m-%d %H:%M").replace(tzinfo=CN_TZ)
        age_hours = max(0.0, (datetime.now(CN_TZ) - pub_dt).total_seconds() / 3600.0)
        if age_hours <= 24:
            recency = 18
        elif age_hours <= 72:
            recency = 13
        elif age_hours <= 168:
            recency = 8
        else:
            recency = 3
    except ValueError:
        recency = 6

    # 5. Source authority
    if row.get("source") == "cninfo_ann":
        auth_pts = 8
    elif str(row.get("media_name") or "") in TIER1_MEDIA:
        auth_pts = 6
    else:
        auth_pts = 3

    total = max(10, min(99, int(title_pts + body_pts + cat_pts + recency + auth_pts)))
    breakdown = (
        f"标题相关 +{title_pts} · 正文提及 +{body_pts} · "
        f"催化词 +{cat_pts} · 时效 +{recency} · 来源 +{auth_pts}"
    )
    return total, breakdown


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

        clamped_limit = max(1, min(limit, 200))
        # When sorting by heat, fetch a wider candidate pool before ranking so
        # high-heat items aren't truncated prematurely by chronological SQL LIMIT.
        sql_limit = max(clamped_limit * 4, 200) if sort == "hot" else clamped_limit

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
        params.append(sql_limit)

        with self._connect() as conn:
            rows = [dict(r) for r in conn.execute(sql, params).fetchall()]

        for r in rows:
            score, breakdown = compute_hot_score(r, query=query)
            r["hot_score"] = score
            r["hot_breakdown"] = breakdown

        if sort == "hot":
            rows.sort(
                key=lambda r: (r["hot_score"], r["published_at"], r["id"]),
                reverse=True,
            )
            rows = rows[:clamped_limit]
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
