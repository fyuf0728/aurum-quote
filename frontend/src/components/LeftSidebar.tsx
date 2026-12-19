export type NavSectionId =
  | "section-overview"
  | "section-metrics"
  | "section-quant"
  | "section-fusion"
  | "section-intel";

interface LeftSidebarProps {
  activeSection: NavSectionId;
  activeSymbol: string;
  recentSymbols: string[];
  quickTickers: { symbol: string; label: string }[];
  intelCount: number;
  onNavigate: (id: NavSectionId) => void;
  onSelectSymbol: (symbol: string) => void;
}

const NAV_ITEMS: { id: NavSectionId; label: string }[] = [
  { id: "section-overview", label: "行情概览" },
  { id: "section-metrics", label: "核心盘口" },
  { id: "section-quant", label: "资金与量化特征" },
  { id: "section-fusion", label: "场内外融合研判" },
  { id: "section-intel", label: "相关资讯与公告" },
];

export function LeftSidebar({
  activeSection,
  activeSymbol,
  recentSymbols,
  quickTickers,
  intelCount,
  onNavigate,
  onSelectSymbol,
}: LeftSidebarProps) {
  return (
    <aside className="left-sidebar" aria-label="页面导航">
      <div className="sidebar-group">
        <span className="sidebar-heading">导航</span>
        <nav className="sidebar-nav">
          {NAV_ITEMS.map((item) => (
            <button
              key={item.id}
              type="button"
              className={`sidebar-link ${activeSection === item.id ? "active" : ""}`}
              onClick={() => onNavigate(item.id)}
            >
              <span>{item.label}</span>
              {item.id === "section-intel" && intelCount > 0 && (
                <span className="sidebar-count">{intelCount}</span>
              )}
            </button>
          ))}
        </nav>
      </div>

      <div className="sidebar-group">
        <span className="sidebar-heading">常用标的</span>
        <div className="sidebar-tickers">
          {quickTickers.map((t) => (
            <button
              key={t.symbol}
              type="button"
              className={`sidebar-ticker-btn ${activeSymbol === t.symbol ? "active" : ""}`}
              onClick={() => onSelectSymbol(t.symbol)}
            >
              <span className="mono">{t.symbol}</span>
              <span className="sidebar-ticker-name">{t.label}</span>
            </button>
          ))}
        </div>
      </div>

      {recentSymbols.length > 0 && (
        <div className="sidebar-group">
          <span className="sidebar-heading">最近查看</span>
          <div className="sidebar-recent">
            {recentSymbols.map((s) => (
              <button
                key={s}
                type="button"
                className={`sym-pill ${activeSymbol === s ? "active" : ""}`}
                onClick={() => onSelectSymbol(s)}
              >
                {s}
              </button>
            ))}
          </div>
        </div>
      )}
    </aside>
  );
}
