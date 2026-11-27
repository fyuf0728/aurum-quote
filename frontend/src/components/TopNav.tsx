import { useEffect, useRef, useState } from "react";
import { fetchStockSearch } from "../services/api";
import type { StockSearchItem } from "../types/stock";

interface TopNavProps {
  currentSymbol: string;
  cnColorMode: boolean;
  onSelectSymbol: (symbol: string) => void;
  onToggleColorMode: () => void;
  onValidationError: (msg: string | null) => void;
}

const SYMBOL_REGEX = /^[A-Za-z0-9._-]{1,16}$/;

export function TopNav({
  currentSymbol,
  cnColorMode,
  onSelectSymbol,
  onToggleColorMode,
  onValidationError,
}: TopNavProps) {
  const [input, setInput] = useState(currentSymbol);
  const [suggestions, setSuggestions] = useState<StockSearchItem[]>([]);
  const [open, setOpen] = useState(false);
  const [activeIdx, setActiveIdx] = useState(-1);
  const [invalid, setInvalid] = useState(false);
  const wrapRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    setInput(currentSymbol);
  }, [currentSymbol]);

  // Close dropdown on outside click
  useEffect(() => {
    const onDocClick = (e: MouseEvent) => {
      if (wrapRef.current && !wrapRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener("mousedown", onDocClick);
    return () => document.removeEventListener("mousedown", onDocClick);
  }, []);

  // Debounced search autocomplete (250ms)
  useEffect(() => {
    if (!open) return;
    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      fetchStockSearch(input, controller.signal)
        .then(({ payload }) => {
          setSuggestions(payload.data.items);
          setActiveIdx(-1);
        })
        .catch(() => {
          // Ignore aborted/transient autocomplete errors
        });
    }, 250);

    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [input, open]);

  const submitSymbol = (raw: string) => {
    const trimmed = raw.trim();
    if (!trimmed) {
      setInvalid(true);
      onValidationError("请输入股票代码，例如 SH600519、600519、AAPL 或 00700.HK。");
      return;
    }
    if (!SYMBOL_REGEX.test(trimmed)) {
      setInvalid(true);
      onValidationError("代码格式不合法：仅支持 1–16 位字母、数字及 . _ - 符号。");
      return;
    }
    setInvalid(false);
    onValidationError(null);
    setOpen(false);
    onSelectSymbol(trimmed.toUpperCase());
  };

  return (
    <header className="top-nav">
      <div className="top-nav-inner">
        <button
          type="button"
          className="brand"
          onClick={() => submitSymbol("SH600519")}
          title="返回默认标的 SH600519"
        >
          <span className="brand-mark">Au</span>
          <span>AURUM QUOTE</span>
        </button>

        <div className="search-wrap" ref={wrapRef}>
          <form
            className={`search-form ${invalid ? "invalid" : ""}`}
            onSubmit={(e) => {
              e.preventDefault();
              if (activeIdx >= 0 && suggestions[activeIdx]) {
                submitSymbol(suggestions[activeIdx].symbol);
              } else {
                submitSymbol(input);
              }
            }}
          >
            <input
              type="text"
              className="search-input"
              placeholder="输入股票代码或拼音，如 600519 / AAPL / NVDA..."
              value={input}
              onFocus={() => setOpen(true)}
              onChange={(e) => {
                setInput(e.target.value);
                setInvalid(false);
                setOpen(true);
              }}
              onKeyDown={(e) => {
                if (!open || suggestions.length === 0) return;
                if (e.key === "ArrowDown") {
                  e.preventDefault();
                  setActiveIdx((idx) => (idx + 1) % suggestions.length);
                } else if (e.key === "ArrowUp") {
                  e.preventDefault();
                  setActiveIdx((idx) => (idx <= 0 ? suggestions.length - 1 : idx - 1));
                } else if (e.key === "Escape") {
                  setOpen(false);
                }
              }}
              aria-label="股票代码搜索框"
              autoComplete="off"
            />
            <button type="submit" className="search-submit">
              查询
            </button>
          </form>

          {open && suggestions.length > 0 && (
            <div className="search-dropdown" role="listbox">
              {suggestions.map((item, idx) => (
                <button
                  key={item.symbol}
                  type="button"
                  className={`search-option ${idx === activeIdx ? "active" : ""}`}
                  onMouseDown={(e) => {
                    e.preventDefault();
                    submitSymbol(item.symbol);
                  }}
                >
                  <span>
                    <span className="search-opt-sym">{item.symbol}</span>
                    <span className="search-opt-name">{item.name}</span>
                  </span>
                  <span className="search-opt-ex">
                    {item.exchange} · {item.currency}
                  </span>
                </button>
              ))}
            </div>
          )}
        </div>

        <button
          type="button"
          className="scheme-btn"
          onClick={onToggleColorMode}
          title="切换 A 股红涨绿跌 / 美港股绿涨红跌"
        >
          {cnColorMode ? "A股 · 红涨绿跌" : "国际 · 绿涨红跌"}
        </button>
      </div>
    </header>
  );
}
