from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health() -> None:
    res = client.get("/api/v1/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["service"] == "aurum-quote-api"


def test_symbol_normalization_and_preset_quote() -> None:
    # Bare 6-digit Shanghai code should normalize to SH600519
    res = client.get("/api/v1/stocks/600519/quote")
    assert res.status_code == 200
    body = res.json()
    assert body["code"] == 0
    assert body["data"]["symbol"] == "SH600519"
    # On ex-dividend days A-share exchanges prefix names with XD/DR (e.g. 'XD贵州茅')
    assert "贵州茅" in body["data"]["name"]
    assert body["data"]["price"] > 0
    assert body["meta"]["adapter"] in ("tencent_live", "akshare_live", "mock_preset")


def test_hk_and_us_normalization() -> None:
    hk = client.get("/api/v1/stocks/00700.hk/quote")
    assert hk.status_code == 200
    assert hk.json()["data"]["symbol"] == "HK00700"

    us = client.get("/api/v1/stocks/aapl/quote")
    assert us.status_code == 200
    assert us.json()["data"]["symbol"] == "AAPL"


def test_deterministic_unknown_symbol() -> None:
    r1 = client.get("/api/v1/stocks/CUSTOM99/quote")
    r2 = client.get("/api/v1/stocks/CUSTOM99/quote")
    assert r1.status_code == 200
    assert r2.status_code == 200
    assert r1.json()["data"]["price"] == r2.json()["data"]["price"]
    assert r1.json()["meta"]["adapter"] == "deterministic_mock"


def test_history_all_ranges() -> None:
    for rng in ("1D", "5D", "1M", "3M", "1Y"):
        res = client.get(f"/api/v1/stocks/NVDA/history?range={rng}")
        assert res.status_code == 200
        data = res.json()["data"]
        pts = data["points"]
        assert len(pts) >= 20
        assert all(p["high"] >= p["low"] for p in pts)
        assert data["indicators"] is not None
        assert pts[-1]["macd_dif"] is not None
        assert pts[-1]["rsi6"] is not None


def test_search_stocks() -> None:
    res = client.get("/api/v1/stocks/search?q=maotai")
    assert res.status_code == 200
    items = res.json()["data"]["items"]
    assert any(item["symbol"] == "SH600519" for item in items)


def test_invalid_symbol_rejected() -> None:
    res = client.get("/api/v1/stocks/INVALID$$$SYM/quote")
    assert res.status_code == 400


def test_spa_root_and_assets_served() -> None:
    res = client.get("/")
    assert res.status_code == 200
    assert "AURUM QUOTE" in res.text or "aurum-quote-api" in res.text

