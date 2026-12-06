# AURUM QUOTE · 黑金极简金融行情终端

前后端彻底分离的现代金融行情 Web 应用，融合 **Apple 官网扁平留白秩序** 与 **Obsidian & Brushed Gold（黑曜石 × 哑光香槟金）** 金融质感，完整跑通「前端输入股票代码 → 后端归一化接收并返回行情 → 前端交互式 K 线与盘口展示」全链路。

> **极简交付信息**
> - 代码仓库：`https://github.com/fyuf0728/aurum-quote`
> - 在线访问（北邮教学服务器）：`http://bupt.ibyteai.com:21783/`
> - 后端接口文档（Swagger UI）：`http://bupt.ibyteai.com:21783/docs`

---

## 核心特性

- **宽容多市场代码归一化**：参考雪球 `SH/SZ/BJ/HK/US` 符号规范，输入 `600519`、`sh600519`、`00700.HK`、`aapl` 或任意自编代码均可自动路由。
- **确定性 Mock 引擎 + 真实源热插拔**：默认 `DATA_SOURCE=mock` 零限流、零崩溃（未知代码按 `SHA-256` 种子生成稳定走势）；设置 `DATA_SOURCE=real` 并安装 `yfinance` 即可无缝切换真实行情，异常自动降级回 Mock。
- **Apple 扁平 × 黑金克制美学**：纯黑 `#000000` 画布、1px 发丝线网格、零 `box-shadow`、`< 8%` 香槟金 `#D4AF6A` 点缀、`tabular-nums` 等宽防抖数字。
- **TradingView Lightweight Charts 交互图表**：支持分时面积线 / K 线蜡烛图、`1D / 5D / 1M / 1Y` 周期、实时十字光标 OHLCV 读数及 A 股（红涨绿跌）/ 国际（绿涨红跌）一键切换。
- **真实 A 股场外资讯与公告流水线（阶段 2）**：
  - 接入 **东方财富个股新闻** 与 **巨潮资讯网（CNINFO）官方公告** 双真实免 Cookie 数据源，支持 6 位代码及中文关键词检索；
  - 内置文本清洗引擎（剥离 HTML 标签、全角空白与「文章来源/免责声明」噪点，统一时间与代码格式）及 SQLite 双层幂等去重（`SHA-256` 唯一索引 + 正文前 80 字近重复指纹），同时留存 `raw_content` 与 `clean_content` 供前端对比查看；
  - 支持每 5 分钟后台定时自动轮询自选股、按时间 / 按热度排序（含悬浮打分明细），以及三栏布局（左侧导航 + 首屏右侧 4 条精简预览 + 下方完整对比详情区）。
- **冷启动与健壮性保障**：首页预热 `/api/v1/health`，请求耗时超过 2.5 秒自动提示状态，底部支持一键展开查看后端原始 JSON 响应。

---

## 目录结构

```text
aurum-quote/
├── docs/api-contract.md        # 标准化 REST JSON 契约文档（含行情与场外情报接口）
├── backend/                    # 后端服务 (FastAPI + Pydantic v2 + SQLite)
│   ├── app/
│   │   ├── main.py             # CORS + 60s TTL 缓存 + 行情/情报接口 + 单端口静态托管
│   │   ├── normalizer.py       # 多市场股票代码宽容归一化器
│   │   ├── schemas.py          # Pydantic v2 模型
│   │   ├── adapters/           # MockDataAdapter & RealDataAdapter
│   │   └── intel/              # 阶段 2: adapter.py, cleaner.py, db.py, pipeline.py, scheduler.py
│   ├── adapter.py              # CP1 命令行抓取快捷入口
│   ├── pipeline.py             # CP2 命令行清洗入库快捷入口
│   ├── tests/                  # Pytest 14 项接口与清洗去重自动化测试
│   └── requirements.txt
└── frontend/                   # 前端应用 (React 19 + Vite + TypeScript)
    ├── src/
    │   ├── components/         # TopNav, LeftSidebar, QuoteHero, StockChart, MetricsGrid, IntelPreviewPanel, IntelFeed
    │   ├── hooks/              # useIntelData.ts (右侧预览与下方详情共享状态 + 定时轮询同步)
    │   ├── services/api.ts     # AbortController 防竞态 + 超时封装
    │   └── styles/tokens.css   # Obsidian-Gold 设计 Token 与三栏响应式布局
    └── package.json
```

---

## 本地开发启动

### 1. 启动后端（FastAPI · 端口 8000）

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

访问 Swagger 接口文档：`http://127.0.0.1:8000/docs`

### 2. 启动前端（React + Vite · 端口 5173）

```bash
cd frontend
npm install
npm run dev
```

访问前端界面：`http://localhost:5173`（Vite 已内置 `/api` 代理至本地 `127.0.0.1:8000`）。

---

## 服务器生产部署（单端口模式）

在 Linux 服务器上，前端先编译静态产物，再由 FastAPI 单进程在指定端口同时托管前端静态资源与 `/api/v1/*` 接口：

```bash
# 1. 本地构建前端静态产物
cd frontend && npm run build

# 2. 服务器安装后端依赖并后台常驻启动（示例端口 21783）
cd backend
pip install -r requirements.txt
export DATA_SOURCE=mock
export STATIC_DIR="../frontend/dist"
nohup uvicorn app.main:app --host 0.0.0.0 --port 21783 > server.log 2>&1 &
```

部署完成后即可通过 `http://<server-host>:21783/` 访问完整界面，通过 `/docs` 调试接口文档。
