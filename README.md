# AURUM QUOTE · 黑金极简金融行情终端

前后端彻底分离的现代金融行情 Web 应用，融合 **Apple 官网扁平留白秩序** 与 **Obsidian & Brushed Gold（黑曜石 × 哑光香槟金）** 金融质感，完整跑通「前端输入股票代码 → 后端归一化接收并返回行情 → 前端交互式 K 线与盘口展示」全链路。

> **极简交付信息**（部署后替换为您的真实链接）
> - 代码仓库：`https://github.com/<your-username>/aurum-quote`
> - 在线访问（Vercel）：`https://<your-project>.vercel.app`
> - 接口文档（Render Swagger）：`https://<your-api>.onrender.com/docs`

---

## 核心特性

- **宽容多市场代码归一化**：参考雪球 `SH/SZ/BJ/HK/US` 符号规范，输入 `600519`、`sh600519`、`00700.HK`、`aapl` 或任意自编代码均可自动路由。
- **确定性 Mock 引擎 + 真实源热插拔**：默认 `DATA_SOURCE=mock` 零限流、零崩溃（未知代码按 `SHA-256` 种子生成稳定走势）；设置 `DATA_SOURCE=real` 并安装 `yfinance` 即可无缝切换真实行情，异常自动降级回 Mock。
- **Apple 扁平 × 黑金克制美学**：纯黑 `#000000` 画布、1px 发丝线网格、零 `box-shadow`、`< 8%` 香槟金 `#D4AF6A` 点缀、`tabular-nums` 等宽防抖数字。
- **TradingView Lightweight Charts 交互图表**：支持分时面积线 / K 线蜡烛图、`1D / 5D / 1M / 1Y` 周期、实时十字光标 OHLCV 读数及 A 股（红涨绿跌）/ 国际（绿涨红跌）一键切换。
- **云端冷启动优雅兜底**：首页静默预热 `/api/v1/health`，请求超过 2.5 秒自动浮现 Render 免费层冷启动提示，底部支持展开查看后端原始 JSON 响应。

---

## 目录结构

```text
aurum-quote/
├── docs/api-contract.md        # 标准化 REST JSON 契约文档
├── backend/                    # Render 部署根目录 (FastAPI + Pydantic v2)
│   ├── app/
│   │   ├── main.py             # CORS + 60s TTL 缓存 + 4 大接口
│   │   ├── normalizer.py       # 多市场股票代码宽容归一化器
│   │   ├── schemas.py          # Pydantic v2 模型
│   │   └── adapters/           # MockDataAdapter & RealDataAdapter
│   ├── tests/test_api.py       # Pytest 接口自动化测试
│   ├── requirements.txt
│   └── render.yaml             # Render 一键部署蓝图
└── frontend/                   # Vercel 部署根目录 (React 19 + Vite + TS)
    ├── src/
    │   ├── components/         # TopNav, QuoteHero, StockChart, MetricsGrid
    │   ├── services/api.ts     # AbortController 防竞态 + 60s 超时封装
    │   └── styles/tokens.css   # Obsidian-Gold 设计 Token
    ├── vercel.json
    └── package.json
```

---

## 本地一键启动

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

## 一键部署到免费云平台（Render + Vercel）

1. **推送代码至 GitHub**：将本项目根目录推送为一个公开仓库。
2. **部署后端至 Render**：
   - 登录 [Render](https://render.com) → **New +** → **Web Service** → 关联仓库。
   - **Root Directory**：`backend`
   - **Build Command**：`pip install -r requirements.txt`
   - **Start Command**：`uvicorn app.main:app --host 0.0.0.0 --port $PORT`
   - 环境变量：`DATA_SOURCE=mock`、`ALLOWED_ORIGINS=*`（上线后可收紧为你的 Vercel 域名）。
   - 部署成功后记录后端地址，例如 `https://aurum-quote-api.onrender.com`。
3. **部署前端至 Vercel**：
   - 登录 [Vercel](https://vercel.com) → **Add New Project** → 导入同一仓库。
   - **Root Directory**：`frontend`（Framework Preset 自动识别为 `Vite`）。
   - 添加环境变量：`VITE_API_BASE_URL=https://aurum-quote-api.onrender.com`（末尾不带 `/`）。
   - 点击 **Deploy**，约 30 秒即可获得公网 HTTPS 在线访问链接。
