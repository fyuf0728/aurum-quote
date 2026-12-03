from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import httpx

CN_TZ = timezone(timedelta(hours=8))
DEFAULT_SAMPLE_PATH = Path(__file__).resolve().parents[2] / "data" / "sample_raw.json"


@dataclass
class RawIntelItem:
    stock_code: str      # 规范化后的股票代码或关键词，如 "600519"
    source: str          # 数据源标识，如 "eastmoney_news" / "cninfo_ann"
    title: str           # 原始标题（可能含 <em> 等高亮标签）
    raw_content: str     # 原始 HTML 或未清洗正文/摘要
    url: str             # 原文直达链接
    published_at: str    # 原始发布时间字符串
    media_name: str = "" # 媒体或披露机构名


def normalize_ashare_query(query: str) -> str:
    """
    Normalize inputs like 'SH600519', '600519.SH', 'sz300750' -> '600519' / '300750'.
    Non-code keywords (e.g. '贵州茅台', '人工智能') are kept trimmed as-is.
    """
    q = (query or "").strip()
    if not q:
        raise ValueError("查询股票代码或关键词不能为空")
    m = re.match(r"^(?:SH|SZ|BJ)?(\d{6})(?:\.(?:SH|SS|SZ|BJ))?$", q, re.IGNORECASE)
    if m:
        return m.group(1)
    return q


class BaseStockAdapter:
    """JuFlow ScraperBaseAdapter-inspired base class for A-share off-market intel."""

    source_name: str = "base"
    headers: dict[str, str] = {
        "User-Agent": (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/124.0.0.0 Safari/537.36"
        ),
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    }

    def fetch(
        self,
        query: str,
        limit: int = 15,
        save_raw_path: Path | None = None,
    ) -> list[RawIntelItem]:
        """Fetch raw unstructured intel records for a stock code or keyword."""
        raise NotImplementedError


class EastmoneyNewsAdapter(BaseStockAdapter):
    """
    Real A-share off-market news adapter backed by Eastmoney public search JSONP API.
    No login cookies required; preserves raw HTML tags & media footer for CP2 cleaning demo.
    """

    source_name = "eastmoney_news"
    endpoint = "https://search-api-web.eastmoney.com/search/jsonp"
    headers = {
        **BaseStockAdapter.headers,
        "Referer": "https://so.eastmoney.com/",
        "Accept": "*/*",
    }

    @staticmethod
    def _parse_jsonp(raw_text: str) -> dict[str, Any]:
        start = raw_text.index("(")
        end = raw_text.rindex(")")
        return json.loads(raw_text[start + 1 : end])

    def _parse_articles(self, query_norm: str, payload: dict[str, Any]) -> list[RawIntelItem]:
        articles = payload.get("result", {}).get("cmsArticleWebOld", []) or []
        items: list[RawIntelItem] = []
        for art in articles:
            title = str(art.get("title") or "").strip()
            body = str(art.get("content") or "").strip()
            media = str(art.get("mediaName") or "东方财富").strip()
            url = str(art.get("url") or "").strip()
            pub_time = str(art.get("date") or "").strip()

            if not title or not url:
                continue

            # Preserve authentic raw structure including HTML tags and source suffix
            raw_content = body if body else title
            if media and f"文章来源：{media}" not in raw_content:
                raw_content = f"<p>{raw_content}</p><p>（文章来源：{media}）</p>"

            items.append(
                RawIntelItem(
                    stock_code=query_norm,
                    source=self.source_name,
                    title=title,
                    raw_content=raw_content,
                    url=url,
                    published_at=pub_time,
                    media_name=media,
                )
            )
        return items

    def fetch(
        self,
        query: str,
        limit: int = 15,
        save_raw_path: Path | None = None,
    ) -> list[RawIntelItem]:
        query_norm = normalize_ashare_query(query)
        inner_param = {
            "uid": "",
            "keyword": query_norm,
            "type": ["cmsArticleWebOld"],
            "client": "web",
            "clientType": "web",
            "clientVersion": "curr",
            "param": {
                "cmsArticleWebOld": {
                    "searchScope": "default",
                    "sort": "default",
                    "pageIndex": 1,
                    "pageSize": max(1, min(limit, 50)),
                    "preTag": "<em>",
                    "postTag": "</em>",
                }
            },
        }
        params = {
            "cb": "jQuery_eastmoney_intel",
            "param": json.dumps(inner_param, ensure_ascii=False, separators=(",", ":")),
        }

        with httpx.Client(timeout=15.0, follow_redirects=True) as client:
            resp = client.get(self.endpoint, params=params, headers=self.headers)
            resp.encoding = "utf-8"
            resp.raise_for_status()
            raw_text = resp.text

        payload = self._parse_jsonp(raw_text)
        if save_raw_path is not None:
            save_raw_path.parent.mkdir(parents=True, exist_ok=True)
            save_raw_path.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )

        return self._parse_articles(query_norm, payload)

    def load_from_sample(
        self,
        query: str = "600519",
        sample_path: Path = DEFAULT_SAMPLE_PATH,
    ) -> list[RawIntelItem]:
        query_norm = normalize_ashare_query(query)
        payload = json.loads(sample_path.read_text(encoding="utf-8"))
        return self._parse_articles(query_norm, payload)


class CninfoAnnouncementAdapter(BaseStockAdapter):
    """
    Secondary real A-share adapter backed by CNINFO (巨潮资讯网) public announcements API.
    Useful both as fallback if Eastmoney rate-limits and for Step 4 multi-source aggregation.
    """

    source_name = "cninfo_ann"
    endpoint = "https://www.cninfo.com.cn/new/hisAnnouncement/query"
    headers = {
        **BaseStockAdapter.headers,
        "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
        "Origin": "https://www.cninfo.com.cn",
        "Referer": "https://www.cninfo.com.cn/new/commonUrl/pageOfSearch?url=disclosure/list/search",
        "X-Requested-With": "XMLHttpRequest",
    }

    @staticmethod
    def _lookup_org_id(client: httpx.Client, code: str) -> tuple[str, str]:
        """
        Resolve CNINFO orgId via lightweight topSearch/query (covers SSE, SZSE, BSE),
        falling back to unified szse_stock.json / bj_stock.json if needed.
        Note: CNINFO uses column='szse' for both Shanghai and Shenzhen A-share queries.
        """
        column = "bse" if code.startswith(("4", "8", "9")) else "szse"
        try:
            res = client.post(
                "https://www.cninfo.com.cn/new/information/topSearch/query",
                data={"keyWord": code, "maxNum": 10},
                headers={
                    **BaseStockAdapter.headers,
                    "Referer": "https://www.cninfo.com.cn/",
                    "X-Requested-With": "XMLHttpRequest",
                },
            )
            res.raise_for_status()
            candidates = res.json()
            if isinstance(candidates, list):
                for entry in candidates:
                    if str(entry.get("code", "")).strip() == code and entry.get("orgId"):
                        return str(entry["orgId"]), column
        except Exception:
            pass

        stock_url = (
            "https://www.cninfo.com.cn/new/data/bj_stock.json"
            if column == "bse"
            else "https://www.cninfo.com.cn/new/data/szse_stock.json"
        )
        resp = client.get(stock_url, headers=BaseStockAdapter.headers)
        resp.raise_for_status()
        for entry in resp.json().get("stockList", []):
            if entry.get("code") == code:
                return str(entry.get("orgId", "")), column
        return "", column

    def fetch(
        self,
        query: str,
        limit: int = 15,
        save_raw_path: Path | None = None,
    ) -> list[RawIntelItem]:
        query_norm = normalize_ashare_query(query)
        is_code = bool(re.fullmatch(r"\d{6}", query_norm))
        end_date = datetime.now(CN_TZ).date()
        start_date = end_date - timedelta(days=365)

        with httpx.Client(timeout=15.0, follow_redirects=True) as client:
            stock_param = ""
            searchkey = ""
            column = "szse"
            if is_code:
                org_id, column = self._lookup_org_id(client, query_norm)
                if org_id:
                    stock_param = f"{query_norm},{org_id}"
                else:
                    searchkey = query_norm
            else:
                searchkey = query_norm

            form = {
                "pageNum": 1,
                "pageSize": max(1, min(limit, 30)),
                "column": column,
                "tabName": "fulltext",
                "plate": "",
                "stock": stock_param,
                "searchkey": searchkey,
                "secid": "",
                "category": "",
                "trade": "",
                "seDate": f"{start_date.isoformat()}~{end_date.isoformat()}",
                "sortName": "",
                "sortType": "",
                "isHLtitle": "true",
            }
            resp = client.post(self.endpoint, data=form, headers=self.headers)
            resp.encoding = "utf-8"
            resp.raise_for_status()
            payload = resp.json()

        if save_raw_path is not None:
            save_raw_path.parent.mkdir(parents=True, exist_ok=True)
            save_raw_path.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )

        items: list[RawIntelItem] = []
        for ann in payload.get("announcements") or []:
            title = str(ann.get("announcementTitle") or "").strip()
            adjunct = str(ann.get("adjunctUrl") or "").strip()
            sec_name = str(ann.get("secName") or "").strip()
            ts_ms = ann.get("announcementTime")
            pub_str = ""
            if isinstance(ts_ms, (int, float)):
                pub_str = datetime.fromtimestamp(ts_ms / 1000.0, tz=CN_TZ).strftime("%Y-%m-%d %H:%M")

            url = f"https://static.cninfo.com.cn/{adjunct}" if adjunct else ""
            if not title or not url:
                continue

            raw_content = f"<p>【上市公司公告】{sec_name}（{query_norm}）：{title}</p><p>公告类型：{ann.get('announcementTypeName') or '法定披露'}；PDF原文：{url}</p>"
            items.append(
                RawIntelItem(
                    stock_code=query_norm,
                    source=self.source_name,
                    title=title,
                    raw_content=raw_content,
                    url=url,
                    published_at=pub_str,
                    media_name="巨潮资讯网",
                )
            )
        return items


def main() -> int:
    parser = argparse.ArgumentParser(
        description="CP1: 拉取 A 股真实场外信息并在命令行打印原始非结构化记录"
    )
    parser.add_argument("query", nargs="?", default="600519", help="股票代码或关键词（如 600519 / 贵州茅台）")
    parser.add_argument("--source", choices=["eastmoney", "cninfo"], default="eastmoney", help="选择数据源")
    parser.add_argument("--limit", type=int, default=15, help="拉取条数上限（默认 15）")
    parser.add_argument("--from-sample", action="store_true", help="从本地 sample_raw.json 读取（免重复请求）")
    parser.add_argument("--no-save", action="store_true", help="不覆盖本地 sample_raw.json")
    parser.add_argument("--json", action="store_true", help="以 JSON 数组输出")
    args = parser.parse_args()

    save_path = None if args.no_save else DEFAULT_SAMPLE_PATH

    if args.source == "cninfo":
        adapter: BaseStockAdapter = CninfoAnnouncementAdapter()
        items = adapter.fetch(args.query, limit=args.limit, save_raw_path=save_path)
    else:
        em = EastmoneyNewsAdapter()
        if args.from_sample:
            items = em.load_from_sample(args.query, DEFAULT_SAMPLE_PATH)
        else:
            items = em.fetch(args.query, limit=args.limit, save_raw_path=save_path)

    if args.json:
        print(json.dumps([asdict(x) for x in items], ensure_ascii=False, indent=2))
        return 0

    print(f"=== CP1 真实场外信息抓取结果 | query={args.query} | source={args.source} | count={len(items)} ===")
    if save_path and not args.from_sample:
        print(f"原始响应已落盘至: {save_path}")
    print("-" * 80)

    for idx, item in enumerate(items, 1):
        snippet = item.raw_content.replace("\n", " ")[:140]
        print(f"[{idx:02d}] {item.title}")
        print(f"     时间: {item.published_at} | 来源: {item.source} ({item.media_name})")
        print(f"     链接: {item.url}")
        print(f"     原文: {snippet}...")

    if len(items) < 10:
        print(f"\n[警告] 仅获取到 {len(items)} 条记录（CP1 验收标准要求 >= 10 条）。", file=sys.stderr)
        return 1

    print("-" * 80)
    print(f"CP1 验收通过：共成功获取 {len(items)} 条真实场外原文记录（>= 10 条）。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
