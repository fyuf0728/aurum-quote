import { useCallback, useEffect, useRef, useState } from "react";
import { fetchSchedulerStatus, listIntelItems, triggerIntelFetch } from "../services/api";
import type {
  IntelFetchResult,
  IntelFetchSource,
  IntelItem,
  IntelSortMode,
  IntelSourceFilter,
  SchedulerStatus,
} from "../types/stock";

export function extractAshareQuery(symbol: string): string {
  const m = symbol.trim().match(/^(?:SH|SZ|BJ)?(\d{6})(?:\.(?:SH|SS|SZ|BJ))?$/i);
  return m ? m[1] : symbol.trim();
}

export function useIntelData(activeSymbol: string) {
  const [queryInput, setQueryInput] = useState(() => extractAshareQuery(activeSymbol));
  const [activeQuery, setActiveQuery] = useState(() => extractAshareQuery(activeSymbol));
  const [fetchSource, setFetchSource] = useState<IntelFetchSource>("eastmoney");
  const [sourceFilter, setSourceFilter] = useState<IntelSourceFilter>("all");
  const [sortMode, setSortMode] = useState<IntelSortMode>("time");

  const [items, setItems] = useState<IntelItem[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(false);
  const [fetching, setFetching] = useState(false);
  const [fetchStats, setFetchStats] = useState<IntelFetchResult | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [scheduler, setScheduler] = useState<SchedulerStatus | null>(null);

  const abortRef = useRef<AbortController | null>(null);
  const lastRunCountRef = useRef<number>(0);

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
        const msg = err instanceof Error ? err.message : "读取数据失败";
        setErrorMsg(`读取失败：${msg}`);
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    },
    []
  );

  useEffect(() => {
    loadStored(activeQuery, sourceFilter, sortMode);
  }, [activeQuery, sourceFilter, sortMode, loadStored]);

  // Poll backend scheduler status every 30s so UI reflects '上次自动更新于 HH:MM'
  useEffect(() => {
    let active = true;
    const pollStatus = async () => {
      try {
        const { payload } = await fetchSchedulerStatus();
        if (!active) return;
        setScheduler(payload);
        if (payload.run_count > lastRunCountRef.current) {
          const prev = lastRunCountRef.current;
          lastRunCountRef.current = payload.run_count;
          if (prev > 0) {
            loadStored(activeQuery, sourceFilter, sortMode);
          }
        }
      } catch {
        // ignore transient scheduler status errors
      }
    };
    pollStatus();
    const timer = window.setInterval(pollStatus, 30_000);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [activeQuery, sourceFilter, sortMode, loadStored]);

  const triggerFetch = useCallback(
    async (customQuery?: string, customSource?: IntelFetchSource) => {
      const target = (customQuery ?? queryInput).trim();
      const src = customSource ?? fetchSource;
      if (!target) {
        setErrorMsg("请输入 6 位股票代码或关键词，例如 600519。");
        return;
      }

      setFetching(true);
      setErrorMsg(null);
      try {
        const result = await triggerIntelFetch(target, src, 15);
        setFetchStats(result);
        setActiveQuery(result.query);
        setQueryInput(result.query);
        await loadStored(result.query, sourceFilter, sortMode);
      } catch (err) {
        const msg = err instanceof Error ? err.message : "抓取失败";
        setErrorMsg(`抓取失败：${msg}`);
      } finally {
        setFetching(false);
      }
    },
    [queryInput, fetchSource, sourceFilter, sortMode, loadStored]
  );

  return {
    queryInput,
    setQueryInput,
    activeQuery,
    fetchSource,
    setFetchSource,
    sourceFilter,
    setSourceFilter,
    sortMode,
    setSortMode,
    items,
    total,
    loading,
    fetching,
    fetchStats,
    errorMsg,
    setErrorMsg,
    scheduler,
    triggerFetch,
  };
}
