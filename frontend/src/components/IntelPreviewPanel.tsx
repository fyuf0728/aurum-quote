import type { IntelItem, IntelSortMode } from "../types/stock";

interface IntelPreviewPanelProps {
  activeQuery: string;
  sortMode: IntelSortMode;
  items: IntelItem[];
  total: number;
  loading: boolean;
  fetching: boolean;
  lastAutoUpdate: string | null;
  onSortModeChange: (m: IntelSortMode) => void;
  onQuickFetch: () => void;
  onOpenDetail: (itemId?: number) => void;
}

function shortSource(src: string): string {
  return src === "cninfo_ann" ? "公告" : "新闻";
}

export function IntelPreviewPanel({
  activeQuery,
  sortMode,
  items,
  total,
  loading,
  fetching,
  lastAutoUpdate,
  onSortModeChange,
  onQuickFetch,
  onOpenDetail,
}: IntelPreviewPanelProps) {
  const previewItems = items.slice(0, 4);

  return (
    <aside className="right-intel-panel" aria-label="相关资讯与公告简览">
      <div className="right-panel-head">
        <div>
          <h2 className="right-panel-title">相关资讯与公告</h2>
          <span className="right-panel-sub mono">
            {activeQuery} · {total > 0 ? `共 ${total} 条` : "暂无缓存"}
            {lastAutoUpdate ? ` · 上次自动更新于 ${lastAutoUpdate}` : ""}
          </span>
        </div>
        <button
          type="button"
          className="refresh-btn"
          onClick={onQuickFetch}
          disabled={fetching}
        >
          {fetching ? "更新中..." : "更新"}
        </button>
      </div>

      <div className="right-panel-sortbar">
        <div className="seg-group" role="tablist" aria-label="右侧排序方式">
          <button
            type="button"
            className={`seg-btn right-seg-btn ${sortMode === "time" ? "active" : ""}`}
            onClick={() => onSortModeChange("time")}
          >
            按时间
          </button>
          <button
            type="button"
            className={`seg-btn right-seg-btn ${sortMode === "hot" ? "active" : ""}`}
            onClick={() => onSortModeChange("hot")}
          >
            按热度
          </button>
        </div>
        <span className="mono" style={{ fontSize: 11, color: "var(--au-mute)" }}>
          显示前 {previewItems.length} 条
        </span>
      </div>

      <div className="right-panel-list">
        {loading && previewItems.length === 0 ? (
          <div className="right-panel-empty">加载中...</div>
        ) : previewItems.length === 0 ? (
          <div className="right-panel-empty">
            <p>暂无 {activeQuery} 的相关资讯</p>
            <button
              type="button"
              className="search-submit"
              style={{ marginTop: 12 }}
              onClick={onQuickFetch}
              disabled={fetching}
            >
              {fetching ? "抓取中..." : "获取最新资讯"}
            </button>
          </div>
        ) : (
          previewItems.map((item) => (
            <button
              key={item.id}
              type="button"
              className="right-preview-card"
              onClick={() => onOpenDetail(item.id)}
              title="点击查看清洗前后详情"
            >
              <div className="right-preview-meta">
                <span className={`intel-source-badge ${item.source === "cninfo_ann" ? "ann" : ""}`}>
                  {shortSource(item.source)}
                </span>
                {sortMode === "hot" ? (
                  <span
                    className="intel-hot-badge mono"
                    title={item.hot_breakdown}
                    data-tooltip={item.hot_breakdown}
                  >
                    热度 {item.hot_score}
                  </span>
                ) : (
                  <span className="mono">{item.published_at}</span>
                )}
              </div>
              <div className="right-preview-title">{item.title}</div>
              <p className="right-preview-excerpt">{item.clean_content}</p>
            </button>
          ))
        )}
      </div>

      <button
        type="button"
        className="right-panel-footer-btn"
        onClick={() => onOpenDetail()}
      >
        <span>查看全部与清洗详情{total > 4 ? `（${total}）` : ""}</span>
        <span className="mono">↓</span>
      </button>
    </aside>
  );
}
