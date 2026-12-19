from pathlib import Path

from app.intel.adapter import DEFAULT_SAMPLE_PATH, RawIntelItem
from app.intel.cleaner import (
    clean_raw_item,
    clean_text,
    clean_title,
    make_content_hash,
    normalize_pub_time,
)
from app.intel.db import IntelRepository
from app.intel.pipeline import run_ingest


def test_clean_title_and_text_strips_html_and_boilerplate() -> None:
    raw_t = "贵州茅台2<em>0</em>2<em>6</em>年中期利润分配方案：拟<em>10</em>派2<em>56</em>元"
    assert clean_title(raw_t) == "贵州茅台2026年中期利润分配方案：拟10派256元"

    raw_body = (
        "<p>贵州茅台(<em>600519</em>)发布中期分红。\u3000\u3000拟派现320.02亿元。</p>"
        "<p>（文章来源：人民财讯）</p>"
        "<p>免责声明：本文仅供参考，不构成投资建议。</p>"
    )
    cleaned = clean_text(raw_body)
    assert "<em>" not in cleaned
    assert "<p>" not in cleaned
    assert "文章来源" not in cleaned
    assert "免责声明" not in cleaned
    assert "\u3000" not in cleaned
    assert "贵州茅台(600519)发布中期分红。" in cleaned


def test_normalize_pub_time_and_hash_stability() -> None:
    assert normalize_pub_time("2026-11-30 10:23:52") == "2026-11-30 10:23:52"
    assert normalize_pub_time("2026-11-30 10:23:00") == "2026-11-30 10:23"
    assert normalize_pub_time("2026/12/2 9:05") == "2026-12-02 09:05"
    assert normalize_pub_time("") == ""
    h1 = make_content_hash("600519", "测试标题", "2026-11-30 10:23:52")
    h2 = make_content_hash("600519", "测试标题", "2026-11-30 22:59")
    assert h1 == h2


def test_cp2_double_ingest_is_idempotent_and_deduplicates_syndicated_body(tmp_path: Path) -> None:
    db_file = tmp_path / "test_intel.db"
    assert DEFAULT_SAMPLE_PATH.is_file(), "CP1 sample_raw.json must exist"

    # First ingest from CP1 real sample (15 articles, including near-duplicate 蓝鲸 reposts)
    stats1, rows1 = run_ingest(
        query="SH600519",
        source="eastmoney",
        limit=15,
        from_sample=True,
        db_path=db_file,
    )
    assert stats1.query == "600519"
    assert stats1.fetched == 15
    assert stats1.inserted >= 10
    assert stats1.skipped_body_dup >= 1  # Real syndicated reposts caught by layer-2 dedup!
    assert len(rows1) == stats1.inserted

    # Verify both raw_content and clean_content are stored
    for r in rows1:
        assert r["stock_code"] == "600519"
        assert r["raw_content"]
        assert r["clean_content"]
        assert "<em>" not in r["title"]
        assert "<em>" not in r["clean_content"]
        assert "文章来源：" not in r["clean_content"]

    # Second ingest on the exact same stock MUST insert 0 new rows (CP2 hard gate!)
    stats2, rows2 = run_ingest(
        query="600519.SH",
        source="eastmoney",
        limit=15,
        from_sample=True,
        db_path=db_file,
    )
    assert stats2.fetched == 15
    assert stats2.inserted == 0
    assert stats2.skipped == 15
    assert len(rows2) == len(rows1)


def test_repository_unique_hash_constraint(tmp_path: Path) -> None:
    repo = IntelRepository(tmp_path / "u.db")
    item = clean_raw_item(
        RawIntelItem(
            stock_code="600519.SH",
            source="eastmoney_news",
            title="<em>600519</em> 公告",
            raw_content="<p>测试正文内容足够长用于校验双字段存储。</p><p>（文章来源：测试网）</p>",
            url="https://example.com/1",
            published_at="2026-12-01 16:30:00",
            media_name="测试网",
        )
    )
    s1 = repo.save_items("600519", "eastmoney_news", [item])
    s2 = repo.save_items("600519", "eastmoney_news", [item])
    assert s1.inserted == 1
    assert s2.inserted == 0
    assert s2.skipped_hash == 1
