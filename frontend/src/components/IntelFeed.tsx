import { useCallback, useEffect, useRef, useState } from "react";
import { listIntelItems, triggerIntelFetch } from "../services/api";
import type {
  IntelFetchResult,
  IntelFetchSource,
  IntelItem,
  IntelSortMode,
  IntelSourceFilter,
  IntelViewMode,
} from "../types/stock";

interface IntelFeedProps {
  activeSymbol: string;
}

function extractAshareQuery(symbol: string): string {
  const m = symbol.trim().match(/^(?:SH|SZ|BJ)?(\d{6})(?:\.(?:SH|SS|SZ|BJ))?$/i);
  return m ? m[1] : symbol.trim();
}

function sourceLabel(src: string): string {
  if (src === "eastmoney_news") return "东方财富新闻";
  if (src === "cninfo_ann") return "巨潮公告";
  return src;
}

export function IntelFeed({ activeSymbol }: IntelFeedProps) {
  const [queryInput, setQueryInput] = useState(() => extractAshareQuery(activeSymbol));
  const [activeQuery, setActiveQuery] = useState(() => extractAshareQuery(activeSymbol));
  const [fetchSource, setFetchSource] = useState<IntelFetchSource>("eastmoney");
  const [sourceFilter, setSourceFilter] = useState<IntelSourceFilter>("all");
  const [sortMode, setSortMode] = useState<IntelSortMode>("time");
  const [viewMode, setViewMode] = useState<IntelViewMode>("compare");

  const [items, setItems] = useState<IntelItem[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(false);
  const [fetching, setFetching] = useState(false);
  const [fetchStats, setFetchStats] = useState<IntelFetchResult | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const abortRef = useRef<AbortController | null>(null);

  // Sync with top bar stock selection when it changes to an A-share code
  useEffect(() => {
    const q = extractAshareQuery(activeSymbol);
    setQueryInput(q);
    setActiveQuery(q);
    setFetchStats(null);
  }, [activeSymbol]);

  const loadStored = useCallback(
    async (q: string, src: IntelSourceFilter, sort: IntelSortMode) => {
      abortRef.current?.abort();
      const controller = new AbortController();
      abortRef.current = controller;

      setLoading(true);
      setErrorMsg(null);
      try {
        const { payload } = await listIntelItems(q, src, sort, controller.signal);
        if (controller.signal.aborted) return;
        setItems(payload.items);
        setTotal(payload.total);
      } catch (err) {
        if (controller.signal.aborted) return;
        const msg = err instanceof Error ? err.message : "读取场外信息失败";
        setErrorMsg(`读取已入库数据失败：${msg}`);
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    },
    []
  );

  useEffect(() => {
    loadStored(activeQuery, sourceFilter, sortMode);
  }, [activeQuery, sourceFilter, sortMode, loadStored]);

  const handleFetch = async (e?: React.FormEvent) => {
    e?.preventDefault();
    const target = queryInput.trim();
    if (!target) {
      setErrorMsg("请输入 6 位 A 股代码（如 600519）或中文关键词。");
      return;
    }

    setFetching(true);
    setErrorMsg(null);
    try {
      const result = await triggerIntelFetch(target, fetchSource, 15);
      setFetchStats(result);
      setActiveQuery(result.query);
      setQueryInput(result.query);
      await loadStored(result.query, sourceFilter, sortMode);
    } catch (err) {
      const msg = err instanceof Error ? err.message : "抓取失败";
      setErrorMsg(`真实数据源抓取失败：${msg}`);
    } finally {
      setFetching(false);
    }
  };

  return (
    <section className="intel-section" aria-label="A股场外信息源与清洗对比">
      <div className="intel-header">
        <div>
          <span className="intel-eyebrow">OFF-MARKET INTELLIGENCE · REAL-TIME PIPELINE</span>
          <h2 className="intel-title">A 股场外情报与公告流（去重清洗入库）</h2>
        </div>

        <form className="intel-fetch-bar" onSubmit={handleFetch}>
          <select
            className="intel-select"
            value={fetchSource}
            onChange={(e) => setFetchSource(e.target.value as IntelFetchSource)}
            aria-label="抓取数据源"
          >
            <option value="eastmoney">东方财富个股新闻</option>
            <option value="cninfo">巨潮上市公司公告</option>
            <option value="all">多源聚合（新闻+公告）</option>
          </select>

          <div className="intel-input-box">
            <input
              type="text"
              className="intel-input"
              value={queryInput}
              onChange={(e) => setQueryInput(e.target.value)}
              placeholder="输入6位代码或关键词，如 600519"
              aria-label="场外情报代码或关键词"
            />
            <button type="submit" className="search-submit" disabled={fetching}>
              {fetching ? "抓取中..." : "立即抓取"}
            </button>
          </div>
        </form>
      </div>

      {/* Filter / View Mode / Sort Controls */}
      <div className="intel-toolbar">
        <div className="seg-wrap">
          <div className="seg-group" role="tablist" aria-label="文本视图切换">
            <button
              type="button"
              className={`seg-btn ${viewMode === "clean" ? "active" : ""}`}
              onClick={() => setViewMode("clean")}
            >
              清洗后文本
            </button>
            <button
              type="button"
              className={`seg-btn ${viewMode === "raw" ? "active" : ""}`}
              onClick={() => setViewMode("raw")}
            >
              原始未清洗
            </button>
            <button
              type="button"
              className={`seg-btn ${viewMode === "compare" ? "active" : ""}`}
              onClick={() => setViewMode("compare")}
            >
              清洗前后对比
            </button>
          </div>

          <div className="seg-group" role="tablist" aria-label="来源过滤">
            <button
              type="button"
              className={`seg-btn ${sourceFilter === "all" ? "active" : ""}`}
              onClick={() => setSourceFilter("all")}
            >
              全部
            </button>
            <button
              type="button"
              className={`seg-btn ${sourceFilter === "eastmoney_news" ? "active" : ""}`}
              onClick={() => setSourceFilter("eastmoney_news")}
            >
              新闻
            </button>
            <button
              type="button"
              className={`seg-btn ${sourceFilter === "cninfo_ann" ? "active" : ""}`}
              onClick={() => setSourceFilter("cninfo_ann")}
            >
              公告
            </button>
          </div>
        </div>

        <div className="seg-wrap" style={{ alignItems: "center" }}>
          <div className="seg-group" role="tablist" aria-label="排序方式">
            <button
              type="button"
              className={`seg-btn ${sortMode === "time" ? "active" : ""}`}
              onClick={() => setSortMode("time")}
            >
              按时间
            </button>
            <button
              type="button"
              className={`seg-btn ${sortMode === "hot" ? "active" : ""}`}
              onClick={() => setSortMode("hot")}
            >
              按热度
            </button>
          </div>
          <span className="mono" style={{ fontSize: 11.5, color: "var(--au-mute)" }}>
            已入库 {total} 条
          </span>
        </div>
      </div>

      {/* Real-time Fetch & Dedup Stats */}
      {fetchStats && (
        <div className="intel-stats-banner" role="status">
          <span>
            标的 {fetchStats.query} · 本次抓回 {fetchStats.fetched} 条 · 新增入库{" "}
            {fetchStats.inserted} 条 · 去重拦截 {fetchStats.skipped} 条（哈希重复{" "}
            {fetchStats.skipped_hash} / 正文同源 {fetchStats.skipped_body_dup}）
          </span>
          <span>SQLite 库内累计 {fetchStats.total_stored} 条</span>
        </div>
      )}

      {errorMsg && (
        <div className="status-banner error" role="alert" style={{ marginTop: 14, marginBottom: 0 }}>
          <span>{errorMsg}</span>
          <button type="button" className="banner-btn" onClick={() => setErrorMsg(null)}>
            关闭
          </button>
        </div>
      )}

      {/* Safe Pure-Text Intelligence Feed List (Zero dangerouslySetInnerHTML) */}
      <div className="intel-list">
        {loading && items.length === 0 ? (
          <div className="intel-empty">正在读取 SQLite 结构化场外信息...</div>
        ) : items.length === 0 ? (
          <div className="intel-empty">
            当前标的 <span className="mono">{activeQuery}</span> 暂无已入库场外情报，请点击右上角「立即抓取」从真实数据源拉取并清洗入库。
          </div>
        ) : (
          items.map((item) => (
            <article className="intel-item" key={item.id}>
              <div className="intel-item-top">
                <a
                  href={item.url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="intel-item-link"
                >
                  {viewMode === "raw" ? item.raw_title || item.title : item.title}
                </a>
                <span className="mono" style={{ fontSize: 11.5, color: "var(--au-mute)", whiteSpace: "nowrap" }}>
                  {item.published_at}
                </span>
              </div>

              <div className="intel-meta-row">
                <span className={`intel-source-badge ${item.source === "cninfo_ann" ? "ann" : ""}`}>
                  {sourceLabel(item.source)}
                </span>
                {item.media_name && <span>媒体: {item.media_name}</span>}
                <span>代码: {item.stock_code}</span>
                <span>SHA256: {item.content_hash.slice(0, 10)}</span>
              </div>

              {viewMode === "clean" && (
                <p className="intel-clean-body">{item.clean_content}</p>
              )}

              {viewMode === "raw" && (
                <div className="intel-raw-box">{item.raw_content}</div>
              )}

              {viewMode === "compare" && (
                <div className="intel-diff-grid">
                  <div className="intel-diff-pane">
                    <span className="intel-diff-label">RAW · 原始未清洗文本（含标签/模板噪点）</span>
                    <div className="intel-raw-box" style={{ border: "none", padding: 0, background: "transparent" }}>
                      {item.raw_title && item.raw_title !== item.title
                        ? `标题原文: ${item.raw_title}\n${item.raw_content}`
                        : item.raw_content}
                    </div>
                  </div>
                  <div className="intel-diff-pane clean">
                    <span className="intel-diff-label">CLEAN · 清洗去噪后结构化文本</span>
                    <p className="intel-clean-body">{item.clean_content}</p>
                  </div>
                </div>
              )}
            </article>
          ))
        )}
      </div>
    </section>
  );
}
