from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.intel.adapter import (
    CninfoAnnouncementAdapter,
    DEFAULT_SAMPLE_PATH,
    EastmoneyNewsAdapter,
    RawIntelItem,
    normalize_ashare_query,
)
from app.intel.cleaner import clean_raw_item
from app.intel.db import DEFAULT_DB_PATH, IngestStats, IntelRepository


@dataclass
class IngestReport:
    stats: IngestStats
    total_stored: int
    sources_used: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


def run_ingest_with_report(
    query: str,
    source: str = "eastmoney",
    limit: int = 15,
    from_sample: bool = False,
    db_path: Path = DEFAULT_DB_PATH,
) -> tuple[IngestReport, list[dict[str, Any]]]:
    query_norm = normalize_ashare_query(query)
    repo = IntelRepository(db_path=db_path)

    raw_items: list[RawIntelItem] = []
    sources_used: list[str] = []
    errors: list[str] = []

    if source in ("eastmoney", "all"):
        em = EastmoneyNewsAdapter()
        try:
            save_path = None if DEFAULT_SAMPLE_PATH.exists() else DEFAULT_SAMPLE_PATH
            em_items = (
                em.load_from_sample(query_norm, DEFAULT_SAMPLE_PATH)
                if from_sample
                else em.fetch(query_norm, limit=limit, save_raw_path=save_path)
            )
            raw_items.extend(em_items)
            if em_items:
                sources_used.append(em.source_name)
        except Exception as exc:  # noqa: BLE001
            errors.append(f"eastmoney_news: {exc}")

    if source in ("cninfo", "all"):
        cn = CninfoAnnouncementAdapter()
        try:
            cn_limit = min(limit, 10) if source == "all" else limit
            cn_items = cn.fetch(query_norm, limit=cn_limit)
            raw_items.extend(cn_items)
            if cn_items:
                sources_used.append(cn.source_name)
        except Exception as exc:  # noqa: BLE001
            errors.append(f"cninfo_ann: {exc}")

    cleaned_items = [clean_raw_item(item) for item in raw_items]
    stats = repo.save_items(query=query_norm, source=source, items=cleaned_items)
    stored = repo.list_items(query=query_norm, limit=max(limit, 50))
    total_stored = repo.count_items(stock_code=query_norm)

    report = IngestReport(
        stats=stats,
        total_stored=total_stored,
        sources_used=sources_used,
        errors=errors,
    )
    return report, stored


def run_ingest(
    query: str,
    source: str = "eastmoney",
    limit: int = 15,
    from_sample: bool = False,
    db_path: Path = DEFAULT_DB_PATH,
) -> tuple[IngestStats, list[dict[str, Any]]]:
    report, stored = run_ingest_with_report(
        query=query,
        source=source,
        limit=limit,
        from_sample=from_sample,
        db_path=db_path,
    )
    return report.stats, stored


def main() -> int:
    parser = argparse.ArgumentParser(description="CP2: 场外文本清洗、双层去重与 SQLite 入库")
    parser.add_argument("query", nargs="?", default="600519", help="股票代码或关键词")
    parser.add_argument("--source", choices=["eastmoney", "cninfo", "all"], default="eastmoney")
    parser.add_argument("--limit", type=int, default=15)
    parser.add_argument("--from-sample", action="store_true", help="读取本地 sample_raw.json（离线验证）")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB_PATH, help="SQLite 数据库路径")
    args = parser.parse_args()

    stats, stored = run_ingest(
        query=args.query,
        source=args.source,
        limit=args.limit,
        from_sample=args.from_sample,
        db_path=args.db,
    )
    print(
        f"=== CP2 入库完成 | query={stats.query} | fetched={stats.fetched} | "
        f"inserted={stats.inserted} | skipped={stats.skipped} "
        f"(hash_dup={stats.skipped_hash}, body_dup={stats.skipped_body_dup}) ==="
    )
    print(f"数据库当前 {stats.query} 总条数: {len(stored)} | DB: {args.db}")
    for row in stored[:3]:
        print("-" * 78)
        print(f"[ID {row['id']}] {row['title']} ({row['published_at']} | {row['media_name']})")
        print(f"  原始(RAW)  : {row['raw_content'][:110]}")
        print(f"  清洗(CLEAN): {row['clean_content'][:110]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
