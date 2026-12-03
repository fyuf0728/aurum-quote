import { useState } from "react";
import type {
  IntelFetchResult,
  IntelFetchSource,
  IntelItem,
  IntelSortMode,
  IntelSourceFilter,
  IntelViewMode,
  SchedulerStatus,
} from "../types/stock";

interface IntelFeedProps {
  queryInput: string;
  activeQuery: string;
  fetchSource: IntelFetchSource;
  sourceFilter: IntelSourceFilter;
  sortMode: IntelSortMode;
  items: IntelItem[];
  total: number;
  loading: boolean;
  fetching: boolean;
  fetchStats: IntelFetchResult | null;
  errorMsg: string | null;
  scheduler: SchedulerStatus | null;
  highlightedId: number | null;
  onQueryInputChange: (v: string) => void;
  onFetchSourceChange: (s: IntelFetchSource) => void;
  onSourceFilterChange: (s: IntelSourceFilter) => void;
  onSortModeChange: (m: IntelSortMode) => void;
  onTriggerFetch: () => void;
  onDismissError: () => void;
}

function sourceLabel(src: string): string {
  if (src === "eastmoney_news") return "东方财富";
  if (src === "cninfo_ann") return "巨潮公告";
  return src;
}

export function IntelFeed({
  queryInput,
  activeQuery,
  fetchSource,
  sourceFilter,
  sortMode,
  items,
  total,
  loading,
  fetching,
  fetchStats,
  errorMsg,
  scheduler,
  highlightedId,
  onQueryInputChange,
  onFetchSourceChange,
  onSourceFilterChange,
  onSortModeChange,
  onTriggerFetch,
  onDismissError,
}: IntelFeedProps) {
  const [viewMode, setViewMode] = useState<IntelViewMode>("compare");

  return (
    <section id="section-intel" className="intel-section" aria-label="相关资讯与公告详情">
      <div className="intel-header">
        <div>
          <h2 className="intel-title">相关资讯与公告</h2>
          <p className="intel-subtitle">
            支持按股票代码或关键词抓取新闻与公告，查看清洗前后文本对比
            {scheduler?.enabled && (
              <span className="mono" style={{ marginLeft: 10, color: "var(--au-gold)" }}>
                · 每 {scheduler.interval_minutes} 分钟自动抓取
                {scheduler.last_run_hhmm
                  ? ` · 上次自动更新于 ${scheduler.last_run_hhmm}`
                  : " · 等待首次轮询"}
              </span>
            )}
          </p>
        </div>

        <form
          className="intel-fetch-bar"
          onSubmit={(e) => {
            e.preventDefault();
            onTriggerFetch();
          }}
        >
          <select
            className="intel-select"
            value={fetchSource}
            onChange={(e) => onFetchSourceChange(e.target.value as IntelFetchSource)}
            aria-label="选择数据源"
          >
            <option value="eastmoney">东方财富新闻</option>
            <option value="cninfo">巨潮公告</option>
            <option value="all">全部来源（新闻+公告）</option>
          </select>

          <div className="intel-input-box">
            <input
              type="text"
              className="intel-input"
              value={queryInput}
              onChange={(e) => onQueryInputChange(e.target.value)}
              placeholder="输入股票代码或关键词，如 600519"
              aria-label="资讯搜索代码或关键词"
            />
            <button type="submit" className="search-submit" disabled={fetching}>
              {fetching ? "抓取中..." : "抓取更新"}
            </button>
          </div>
        </form>
      </div>

      {/* View / Source Filter / Sort Controls */}
      <div className="intel-toolbar">
        <div className="seg-wrap">
          <div className="seg-group" role="tablist" aria-label="文本视图">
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
              原始文本
            </button>
            <button
              type="button"
              className={`seg-btn ${viewMode === "compare" ? "active" : ""}`}
              onClick={() => setViewMode("compare")}
            >
              对比视图
            </button>
          </div>

          <div className="seg-group" role="tablist" aria-label="来源过滤">
            <button
              type="button"
              className={`seg-btn ${sourceFilter === "all" ? "active" : ""}`}
              onClick={() => onSourceFilterChange("all")}
            >
              全部
            </button>
            <button
              type="button"
              className={`seg-btn ${sourceFilter === "eastmoney_news" ? "active" : ""}`}
              onClick={() => onSourceFilterChange("eastmoney_news")}
            >
              新闻
            </button>
            <button
              type="button"
              className={`seg-btn ${sourceFilter === "cninfo_ann" ? "active" : ""}`}
              onClick={() => onSourceFilterChange("cninfo_ann")}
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
              onClick={() => onSortModeChange("time")}
            >
              按时间
            </button>
            <button
              type="button"
              className={`seg-btn ${sortMode === "hot" ? "active" : ""}`}
              onClick={() => onSortModeChange("hot")}
            >
              按热度
            </button>
          </div>
          <span className="mono" style={{ fontSize: 11.5, color: "var(--au-mute)" }}>
            共 {total} 条
          </span>
        </div>
      </div>

      {/* Fetch & Dedup Stats */}
      {fetchStats && (
        <div className="intel-stats-banner" role="status">
          <span>
            {fetchStats.query} · 本次获取 {fetchStats.fetched} 条 · 新增 {fetchStats.inserted} 条 · 去重跳过{" "}
            {fetchStats.skipped} 条（哈希重复 {fetchStats.skipped_hash} / 正文同源 {fetchStats.skipped_body_dup}）
          </span>
          <span>库内共 {fetchStats.total_stored} 条</span>
        </div>
      )}

      {errorMsg && (
        <div className="status-banner error" role="alert" style={{ marginTop: 14, marginBottom: 0 }}>
          <span>{errorMsg}</span>
          <button type="button" className="banner-btn" onClick={onDismissError}>
            关闭
          </button>
        </div>
      )}

      {/* Pure-text safe list */}
      <div className="intel-list">
        {loading && items.length === 0 ? (
          <div className="intel-empty">正在读取已保存的资讯与公告...</div>
        ) : items.length === 0 ? (
          <div className="intel-empty">
            暂无 <span className="mono">{activeQuery}</span> 的资讯记录，点击右上角「抓取更新」即可获取最新内容。
          </div>
        ) : (
          items.map((item) => (
            <article
              id={`intel-item-${item.id}`}
              className={`intel-item ${highlightedId === item.id ? "highlighted" : ""}`}
              key={item.id}
            >
              <div className="intel-item-top">
                <a
                  href={item.url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="intel-item-link"
                >
                  {viewMode === "raw" ? item.raw_title || item.title : item.title}
                </a>
                {sortMode === "hot" ? (
                  <span
                    className="intel-hot-badge mono"
                    title={item.hot_breakdown}
                    data-tooltip={item.hot_breakdown}
                  >
                    热度 {item.hot_score}
                  </span>
                ) : (
                  <span className="mono" style={{ fontSize: 11.5, color: "var(--au-mute)", whiteSpace: "nowrap" }}>
                    {item.published_at}
                  </span>
                )}
              </div>

              <div className="intel-meta-row">
                <span className={`intel-source-badge ${item.source === "cninfo_ann" ? "ann" : ""}`}>
                  {sourceLabel(item.source)}
                </span>
                {item.media_name && <span>{item.media_name}</span>}
                {sortMode === "hot" && <span>{item.published_at}</span>}
                <span>代码 {item.stock_code}</span>
                <span>指纹 {item.content_hash.slice(0, 10)}</span>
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
                    <span className="intel-diff-label">原始文本</span>
                    <div className="intel-raw-box" style={{ border: "none", padding: 0, background: "transparent" }}>
                      {item.raw_title && item.raw_title !== item.title
                        ? `标题原文: ${item.raw_title}\n${item.raw_content}`
                        : item.raw_content}
                    </div>
                  </div>
                  <div className="intel-diff-pane clean">
                    <span className="intel-diff-label">清洗后文本</span>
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
