# AURUM QUOTE · A 股多模态金融量化分析终端

面向北京邮电大学《多模态机器学习》课程四阶段实践构建的前后端分离金融分析系统，完整贯通 **阶段 1 基础架构与行情看板 → 阶段 2 场外新闻与公告流水线 → 阶段 3 A 股真实行情与量化指标 → 阶段 4 场内外时空对齐与跨模态决策级融合研判**。

> **项目交付信息**
> - 代码仓库：`https://github.com/fyuf0728/aurum-quote`
> - 在线访问（北邮教学服务器）：`http://bupt.ibyteai.com:21783/`（校园网直连 IP：`http://10.122.239.20:21783/`）
> - 后端接口文档（Swagger UI）：`http://bupt.ibyteai.com:21783/docs`

---

## 核心功能模块（阶段 1 – 4）

### 阶段 1 · 前后端分离架构与宽容代码路由
- 参考雪球 `SH/SZ/BJ/HK/US` 代码规范，输入 `600519`、`sh600519`、`300750`、`00700.HK`、`AAPL` 均可自动归一化。
- 采用 Obsidian & Brushed Gold（黑曜石 × 哑光香槟金）金融视觉体系，支持 A 股（红涨绿跌）/ 国际（绿涨红跌）一键切换。

### 阶段 2 · 场外新闻与官方公告采集流水线（`backend/app/intel/`）
- 双真实免 Cookie 源：**东方财富个股新闻** + **巨潮资讯网（CNINFO）官方公告**。
- 文本清洗保留秒级发布时间精度（不伪造缺失时间），双层 SQLite 幂等去重（`SHA-256` 唯一索引 + 正文前 80 字近重复指纹），留存 `raw_content` / `clean_content` 对照；内置每 5 分钟后台定时轮询与按时间/热度排序。

### 阶段 3 · A 股真实行情与量化特征引擎（`backend/app/quant/`）
- 默认 `DATA_SOURCE=real`，接入腾讯财经前复权日线/分时（支持 AkShare 备用）与新浪财经主力资金流。
- 后端计算均线（MA5/10/20）、布林带（BOLL）、MACD、RSI、5 维结构化盘面特征（跳空、实体、上下影线、相对量能）、放量/涨跌停异动标记及大盘/行业基准对比；前端支持 **TradingView Lightweight Charts** 与 **Apache ECharts** 双金融图表库自由切换。

### 阶段 4 · 场内外时空对齐与决策级跨模态融合（`backend/app/fusion/`）
- **严格防未来泄漏对齐（`aligner.py`）**：按新闻原始发布时间（保留秒级精度，绝不使用抓取时间）与已收盘 K 线严格截断至决策锚点 `T_anchor`，内置双重硬断言；正式真实模式下禁止模拟行情回退进入融合研判。
- **大模型新闻量化提取（`text_quant.py`）**：调用 OpenAI 兼容网关（北邮人人有算力 `deepseek-v4.1-flash`，支持自动故障切换 `qwen3.8-27b` / `glm-5.3-flash-test`）批量提取窗口内全部对齐新闻的事件类别、方向、极性分、影响强度与原文依据，模型漏回项单独置零权重排除；由 Python 确定性聚合窗口向量 `u_win = [S_ext, I_ext, D_ext]`。
- **历史收益率分块自助抽样 + 显式决策级融合（`fusion_core.py`）**：
  - 受教学服务器纯 CPU 环境约束（未部署 283.7M GPU 版 KiT 模型权重），场内侧采用基于截断历史收益的 **16 路径两日块自助抽样（Block Bootstrap）** 结合第 3 步技术指标估计未来 5 日路径分布统计量（`μ_ret, σ_vol, P_up_in, q05..q95`）；
  - 显式计算 `Z_in`、`Z_ext`、波动率门控 `vol_gate` 与 `P_fusion = sigmoid(vol_gate · (Z_in + Z_ext))`、`CSI = 100 × P_fusion`，并由受只读证据 JSON 约束的大模型生成中文综合研判（标注未校准分值声明），支持导出 `.md` 与 `.json`；默认缓存 30 分钟并对同参数并发请求自动合并去重以节省 Token。
- **三项拓展实验室**：
  1. **新闻→盘面异动传导图谱（`event_graph.py`）**：严格满足 `pub_time <= anomaly_bar_close_time`，SVG 交互展示传导时滞与机制（附非因果声明）。
  2. **多角色 AI 对抗辩论（`debate.py`）**：多头分析师 Bull 与空头分析师 Bear 基于同一只读证据并行立论，风控裁判 Judge 核查事实并给出多空权重与失效条件。
  3. **严格时间顺序滚动消融实验（`ablation.py`）**：3 折 Purged Expanding Window（含 `T+H` 标签隔离带，禁止随机打乱，均值方差仅在训练集拟合），采用 L2 逻辑回归对比「仅场内盘面特征」「仅场外纯文本特征」「场内外融合特征」的 Accuracy、ROC-AUC、Spearman RankIC 与 Brier 误差。

---

## 目录结构

```text
aurum-quote/
├── backend/
│   ├── .env.example            # 环境变量模板（复制为 backend/.env 并填入真实 LLM_API_KEY）
│   ├── app/
│   │   ├── main.py             # FastAPI 主入口（行情/情报/融合/辩论/图谱/消融 + 单端口托管）
│   │   ├── adapters/           # RealDataAdapter（腾讯/新浪/AkShare）与 MockDataAdapter
│   │   ├── intel/              # 阶段 2: 采集、清洗、SQLite 幂等去重、定时调度
│   │   ├── quant/              # 阶段 3: MA/BOLL/MACD/RSI/异动标记/基准对比
│   │   └── fusion/             # 阶段 4: aligner, llm_client, text_quant, fusion_core, debate, event_graph, ablation
│   ├── run_analysis.py         # 阶段 4 一键命令行导出单股 analysis.md 与 metrics.json
│   ├── tests/                  # Pytest 自动化测试套件（覆盖阶段 1–4 全部核心逻辑）
│   └── requirements.txt
└── frontend/
    └── src/
        ├── components/         # StockChart, EChartsStockChart, IntelFeed, FusionPanel, FusionCharts, FusionBonusLabs
        ├── services/api.ts     # REST API 客户端
        └── styles/tokens.css   # 黑金极简设计 Token
```

---

## 本地启动与复现指南

### 1. 配置大模型环境变量（必需，切勿提交密钥）

```bash
cd backend
cp .env.example .env
# 编辑 backend/.env，将 LLM_API_KEY 替换为你的真实密钥（如北邮人人有算力网关密钥）
```

> **调用成本提示**：首页打开或切换股票时，若 30 分钟缓存未命中将自动调用大模型生成融合研判；同一参数的并发请求会自动合并，缓存命中时新增 0 tokens。部署公网时建议配置访问控制或预算上限。

### 2. 启动后端（FastAPI · 默认真实模式 `DATA_SOURCE=real`）

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

### 3. 启动前端（React 19 + Vite + TypeScript）

```bash
cd frontend
npm install
npm run dev
```

### 4. 一键命令行导出单股融合分析报告（阶段 4 交付件）

```bash
cd backend
.venv/bin/python run_analysis.py --code SH600519 --lookback 10
# 输出位于 backend/outputs/SH600519_analysis.md 与 backend/outputs/SH600519_metrics.json
```

### 5. 运行自动化测试

```bash
cd backend && .venv/bin/pytest -v
cd frontend && npm run build
```

---

## 学术免责声明

本项目仅用于北京邮电大学《多模态机器学习》课程教学与学术研究，系统输出的未校准综合分值、CSI 指数及大模型研判文本均不构成任何投资建议。
