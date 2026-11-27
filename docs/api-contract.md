# Aurum Quote — REST API Contract (v1)

所有接口统一返回 `{ code, message, data, meta }` 信封格式（`/api/v1/health` 除外，保持轻量探针结构）。

## 1. `GET /api/v1/health`
Render 存活探针与前端冷启动预热接口。

```json
{
  "status": "ok",
  "service": "aurum-quote-api",
  "data_source": "mock",
  "version": "1.0.0",
  "timestamp": "2026-11-27T14:58:02Z"
}
```

## 2. `GET /api/v1/stocks/search?q={query}&limit=8`
支持股票代码前缀、中文简称、英文简称与拼音联想。

```json
{
  "code": 0,
  "message": "ok",
  "data": {
    "query": "maotai",
    "items": [
      { "symbol": "SH600519", "name": "贵州茅台", "exchange": "SSE", "market": "CN", "currency": "CNY" }
    ]
  },
  "meta": { "adapter": "mock", "is_mock": true, "cached": false }
}
```

## 3. `GET /api/v1/stocks/{symbol}/quote`
支持宽容代码归一化（如 `600519` -> `SH600519`、`00700.HK` -> `HK00700`、`aapl` -> `AAPL`）。

```json
{
  "code": 0,
  "message": "ok",
  "data": {
    "symbol": "SH600519",
    "name": "贵州茅台",
    "exchange": "SSE",
    "market": "CN",
    "currency": "CNY",
    "price": 1548.20,
    "change": 26.40,
    "change_pct": 1.73,
    "open": 1525.00,
    "prev_close": 1521.80,
    "high": 1556.00,
    "low": 1519.50,
    "volume": 3421800,
    "turnover": 5284120000,
    "pe_ttm": 22.64,
    "market_cap": 1944800000000,
    "updated_at": "2026-11-27T14:58:02+08:00"
  },
  "meta": { "adapter": "mock_preset", "is_mock": true, "cached": false }
}
```

## 4. `GET /api/v1/stocks/{symbol}/history?range={1D|5D|1M|1Y}`
返回数组直接兼容 TradingView Lightweight Charts（`time` 字段为 UNIX 秒或 `YYYY-MM-DD`）。

```json
{
  "code": 0,
  "message": "ok",
  "data": {
    "symbol": "SH600519",
    "range": "1M",
    "interval": "1d",
    "points": [
      { "time": "2026-11-25", "open": 1508.0, "high": 1524.5, "low": 1501.2, "close": 1518.6, "volume": 2984000 }
    ]
  },
  "meta": { "adapter": "mock_preset", "is_mock": true, "cached": false }
}
```
