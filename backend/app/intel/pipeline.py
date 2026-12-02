from __future__ import annotations

import argparse
from pathlib import Path

from app.intel.adapter import (
    CninfoAnnouncementAdapter,
    DEFAULT_SAMPLE_PATH,
    EastmoneyNewsAdapter,
    normalize_ashare_query,
)
from app.intel.cleaner import clean_raw_item
from app.intel.db import DEFAULT_DB_PATH, IngestStats, IntelRepository


def run_ingest(
    query: str,
    source: str = "eastmoney",
    limit: int = 15,
    from_sample: bool = False,
    db_path: Path = DEFAULT_DB_PATH,
) -> tuple[IngestStats, list[dict]]:
    query_norm = normalize_ashare_query(query)
    repo = IntelRepository(db_path=db_path)

    if source == "cninfo":
        raw_items = CninfoAnnouncementAdapter().fetch(query_norm, limit=limit)
    elif source == "all":
        raw_items = []
        try:
            raw_items.extend(
                EastmoneyNewsAdapter().load_from_sample(query_norm, DEFAULT_SAMPLE_PATH)
                if from_sample
                else EastmoneyNewsAdapter().fetch(query_norm, limit=limit)
            )
        except Exception:
            pass
        if not from_sample:
            try:
                raw_items.extend(CninfoAnnouncementAdapter().fetch(query_norm, limit=min(limit, 10)))
            except Exception:
                pass
    else:
        em = EastmoneyNewsAdapter()
        raw_items = (
            em.load_from_sample(query_norm, DEFAULT_SAMPLE_PATH)
            if from_sample
            else em.fetch(query_norm, limit=limit, save_raw_path=DEFAULT_SAMPLE_PATH)
        )

    cleaned_items = [clean_raw_item(item) for item in raw_items]
    stats = repo.save_items(query=query_norm, source=source, items=cleaned_items)
    stored = repo.list_items(query=query_norm, limit=limit)
    return stats, stored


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
