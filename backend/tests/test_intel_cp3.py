from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_intel_fetch_and_list_endpoints(tmp_path: Path, monkeypatch) -> None:
    db_file = tmp_path / "api_intel.db"
    monkeypatch.setenv("INTEL_DB_PATH", str(db_file))
    monkeypatch.setenv("INTEL_USE_SAMPLE", "1")

    # 1st fetch: should ingest deduplicated records from sample_raw.json
    r1 = client.post("/api/intel/fetch", json={"query": "SH600519", "source": "eastmoney", "limit": 15})
    assert r1.status_code == 200
    body1 = r1.json()
    assert body1["query"] == "600519"
    assert body1["fetched"] >= 10
    assert body1["inserted"] >= 10
    assert body1["inserted"] + body1["skipped"] == body1["fetched"]
    assert body1["total_stored"] == body1["inserted"]
    inserted_count = body1["inserted"]

    # 2nd fetch: idempotency check (0 new insertions)
    r2 = client.post("/api/intel/fetch", json={"query": "600519", "source": "eastmoney", "limit": 15})
    assert r2.status_code == 200
    body2 = r2.json()
    assert body2["inserted"] == 0
    assert body2["skipped"] == body2["fetched"]

    # Query stored records via GET /api/intel (both time & hot sort, normalized query)
    q_time = client.get("/api/intel?query=SH600519&source=all&sort=time")
    assert q_time.status_code == 200
    data_time = q_time.json()
    assert data_time["total"] == inserted_count
    first = data_time["items"][0]
    assert first["stock_code"] == "600519"
    assert first["raw_content"]
    assert first["clean_content"]
    assert "<em>" not in first["clean_content"]
    assert "文章来源：" not in first["clean_content"]

    q_hot = client.get("/api/intel?query=600519&source=eastmoney_news&sort=hot")
    assert q_hot.status_code == 200
    hot_items = q_hot.json()["items"]
    assert len(hot_items) == inserted_count
    scores = [item["hot_score"] for item in hot_items]
    assert scores == sorted(scores, reverse=True)
    assert max(scores) > min(scores)
    assert "标题相关" in hot_items[0]["hot_breakdown"]
    assert "时效" in hot_items[0]["hot_breakdown"]
    # Hot ranking should differ from pure chronological order
    time_ids = [item["id"] for item in data_time["items"]]
    hot_ids = [item["id"] for item in hot_items]
    assert hot_ids != time_ids

    # Small limit with sort=hot must still return global top-heat items, not top-N recent
    q_hot_top2 = client.get("/api/intel?query=600519&source=eastmoney_news&sort=hot&limit=2")
    assert q_hot_top2.status_code == 200
    assert [x["id"] for x in q_hot_top2.json()["items"]] == hot_ids[:2]


def test_intel_scheduler_status_and_manual_run(tmp_path: Path, monkeypatch) -> None:
    db_file = tmp_path / "sched_intel.db"
    monkeypatch.setenv("INTEL_DB_PATH", str(db_file))
    monkeypatch.setenv("INTEL_USE_SAMPLE", "1")

    st0 = client.get("/api/intel/scheduler")
    assert st0.status_code == 200
    assert st0.json()["interval_minutes"] >= 1

    r1 = client.post("/api/intel/scheduler/run")
    assert r1.status_code == 200
    body1 = r1.json()
    assert body1["run_count"] >= 1
    assert body1["last_run_hhmm"] and len(body1["last_run_hhmm"]) == 5
    assert len(body1["last_summary"]) >= 1

    r2 = client.post("/api/intel/scheduler/run")
    assert r2.status_code == 200
    assert all(entry["inserted"] == 0 for entry in r2.json()["last_summary"])
