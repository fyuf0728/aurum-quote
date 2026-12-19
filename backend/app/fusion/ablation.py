from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any, Sequence

from app.fusion.aligner import bar_close_datetime, parse_cn_datetime
from app.quant.indicators import attach_indicators
from app.schemas import HistoryPoint

# Lightweight financial sentiment lexicon for historical backtest days (zero LLM latency/cost)
_POS_WORDS = (
    "分红", "派现", "预增", "增长", "净流入", "增持", "回购", "突破", "创新高",
    "利好", "超预期", "大单", "净买", "回暖", "景气", "上调", "盈利", "扩产",
)
_NEG_WORDS = (
    "减持", "亏损", "下滑", "净流出", "跌停", "下调", "处罚", "警示", "诉讼",
    "利空", "不及预期", "暴跌", "抛压", "承压", "违约", "退市", "质押", "风险",
)


@dataclass
class AblationGroupMetrics:
    name: str
    feature_set: str
    feature_count: int
    accuracy_pct: float
    auc: float
    rank_ic: float
    brier_score: float


@dataclass
class RollingFoldInfo:
    fold: int
    train_start: str
    train_end: str
    val_start: str
    val_end: str
    train_size: int
    val_size: int
    fusion_acc_pct: float
    onmarket_acc_pct: float


@dataclass
class FeatureImportanceItem:
    feature: str
    modality: str
    weight: float


@dataclass
class CalibrationSummary:
    eval_samples: int
    val_period: str
    horizon_days: int
    raw_accuracy_pct: float
    raw_auc: float
    raw_brier: float
    raw_ece: float
    cal_accuracy_pct: float
    cal_auc: float
    cal_brier: float
    cal_ece: float
    note: str


@dataclass
class RollingAblationResult:
    symbol: str
    total_samples: int
    news_covered_days: int
    horizon_days: int
    split_protocol: str
    zero_leakage_verified: bool
    groups: list[AblationGroupMetrics] = field(default_factory=list)
    folds: list[RollingFoldInfo] = field(default_factory=list)
    top_features: list[FeatureImportanceItem] = field(default_factory=list)
    calibration: CalibrationSummary | None = None
    conclusion: str = ""


def _lexicon_polarity(title: str, content: str) -> float:
    text = f"{title} {title} {content}"
    pos = sum(1 for w in _POS_WORDS if w in text)
    neg = sum(1 for w in _NEG_WORDS if w in text)
    if pos == 0 and neg == 0:
        return 0.0
    return max(-1.0, min(1.0, (pos - neg) / (pos + neg + 1.0)))


def _sigmoid(x: float) -> float:
    x = max(-20.0, min(20.0, x))
    return 1.0 / (1.0 + math.exp(-x))


def _standardize_fit_transform(
    X_train: list[list[float]], X_val: list[list[float]]
) -> tuple[list[list[float]], list[list[float]]]:
    """Fit mean/std strictly on X_train ONLY (zero val leakage!) and transform both."""
    d = len(X_train[0])
    n = len(X_train)
    means = [sum(row[j] for row in X_train) / n for j in range(d)]
    stds = []
    for j in range(d):
        var = sum((row[j] - means[j]) ** 2 for row in X_train) / max(1, n - 1)
        stds.append(math.sqrt(var) if var > 1e-12 else 1.0)

    def _apply(rows: list[list[float]]) -> list[list[float]]:
        return [[(row[j] - means[j]) / stds[j] for j in range(d)] for row in rows]

    return _apply(X_train), _apply(X_val)


def _fit_l2_logistic(
    X: list[list[float]], y: list[int], reg: float = 1.5, lr: float = 0.08, epochs: int = 160
) -> tuple[list[float], float]:
    """Pure-Python L2-regularized Logistic Regression via batch gradient descent."""
    n = len(X)
    d = len(X[0])
    w = [0.0] * d
    b = 0.0
    for _ in range(epochs):
        gw = [0.0] * d
        gb = 0.0
        for i in range(n):
            z = b + sum(w[j] * X[i][j] for j in range(d))
            err = _sigmoid(z) - y[i]
            gb += err
            for j in range(d):
                gw[j] += err * X[i][j]
        b -= lr * (gb / n)
        for j in range(d):
            w[j] -= lr * (gw[j] / n + (reg / n) * w[j])
    return w, b


def _predict_proba(X: list[list[float]], w: list[float], b: float) -> list[float]:
    return [_sigmoid(b + sum(w[j] * row[j] for j in range(len(w)))) for row in X]


def _roc_auc(y_true: Sequence[int], probs: Sequence[float]) -> float:
    pairs = sorted(zip(probs, y_true), key=lambda p: p[0])
    pos = sum(y_true)
    neg = len(y_true) - pos
    if pos == 0 or neg == 0:
        return 0.5
    rank_sum = 0.0
    i = 0
    while i < len(pairs):
        j = i
        while j + 1 < len(pairs) and pairs[j + 1][0] == pairs[i][0]:
            j += 1
        avg_rank = (i + j + 2) / 2.0
        for k in range(i, j + 1):
            if pairs[k][1] == 1:
                rank_sum += avg_rank
        i = j + 1
    return (rank_sum - pos * (pos + 1) / 2.0) / (pos * neg)


def _spearman_rank_ic(scores: Sequence[float], returns: Sequence[float]) -> float:
    n = len(scores)
    if n < 3:
        return 0.0

    def _ranks(vals: Sequence[float]) -> list[float]:
        indexed = sorted(enumerate(vals), key=lambda x: x[1])
        out = [0.0] * n
        i = 0
        while i < n:
            j = i
            while j + 1 < n and indexed[j + 1][1] == indexed[i][1]:
                j += 1
            avg_r = (i + j) / 2.0
            for k in range(i, j + 1):
                out[indexed[k][0]] = avg_r
            i = j + 1
        return out

    rx = _ranks(scores)
    ry = _ranks(returns)
    mx = sum(rx) / n
    my = sum(ry) / n
    num = sum((rx[i] - mx) * (ry[i] - my) for i in range(n))
    den_x = math.sqrt(sum((rx[i] - mx) ** 2 for i in range(n)))
    den_y = math.sqrt(sum((ry[i] - my) ** 2 for i in range(n)))
    if den_x < 1e-9 or den_y < 1e-9:
        return 0.0
    return num / (den_x * den_y)


def _expected_calibration_error(y_true: Sequence[int], probs: Sequence[float], n_bins: int = 5) -> float:
    """Compute standard n-bin Expected Calibration Error (ECE) on out-of-sample predictions."""
    n = len(y_true)
    if n == 0:
        return 0.0
    ece = 0.0
    for b in range(n_bins):
        lo = b / n_bins
        hi = (b + 1) / n_bins
        idxs = [
            i
            for i, p in enumerate(probs)
            if (lo <= p < hi) or (b == n_bins - 1 and p == 1.0)
        ]
        if not idxs:
            continue
        avg_conf = sum(probs[i] for i in idxs) / len(idxs)
        avg_acc = sum(y_true[i] for i in idxs) / len(idxs)
        ece += (len(idxs) / n) * abs(avg_acc - avg_conf)
    return round(ece, 4)


def run_rolling_ablation(
    symbol: str,
    raw_bars: Sequence[HistoryPoint],
    raw_news_rows: Sequence[dict[str, Any]],
    horizon_days: int = 3,
    lookback_days: int = 7,
) -> RollingAblationResult:
    """
    PPT Slide 13: Strictly chronological 3-fold Expanding-Window ML ablation experiment
    comparing:
      1) On-market only (f_in)
      2) Off-market only (f_ext, strictly pub_time <= bar_t 15:00)
      3) Multimodal Fusion (f_in + f_ext)
    Standardization & weights are fit EXCLUSIVELY on each fold's past training window.
    """
    enriched, _, _, _ = attach_indicators(raw_bars, trim_to=None, symbol=symbol, is_daily=True)
    if len(enriched) < 60:
        raise ValueError("历史日线不足 60 根，无法开展时间序列滚动消融实验。")

    # Pre-parse news timestamps & lexical polarity once
    parsed_news: list[tuple[Any, float]] = []
    for row in raw_news_rows:
        pdt = parse_cn_datetime(str(row.get("published_at") or ""))
        if pdt is None:
            continue
        pol = _lexicon_polarity(str(row.get("title") or ""), str(row.get("clean_content") or ""))
        parsed_news.append((pdt, pol))

    # Build chronological sample table over trailing ~120 valid bars
    start_idx = max(25, len(enriched) - 125 - horizon_days)
    end_idx = len(enriched) - horizon_days

    dates: list[str] = []
    X_in_all: list[list[float]] = []
    X_ext_all: list[list[float]] = []
    y_bin: list[int] = []
    y_ret: list[float] = []
    news_covered = 0

    in_names = [
        ("5日动量", "场内"),
        ("10日动量", "场内"),
        ("20日波动率", "场内"),
        ("RSI12", "场内"),
        ("MACD柱", "场内"),
        ("跳空幅度 r_gap", "场内"),
        ("实体涨跌 r_body", "场内"),
        ("相对量能 v_rel", "场内"),
    ]
    ext_names = [
        ("窗口新闻情绪", "场外"),
        ("新闻热度(对数条数)", "场外"),
        ("利好新闻占比", "场外"),
        ("窗口情绪分歧度", "场外"),
    ]
    inter_names = [
        ("情绪×波动交互项", "融合交互"),
    ]
    X_inter_all: list[list[float]] = []
    Z_formula_all: list[float] = []
    vol_history: list[float] = []

    vols = [float(max(1, b.volume)) for b in enriched]
    for i in range(start_idx, end_idx):
        b = enriched[i]
        b_dt = bar_close_datetime(b.time)
        prev = enriched[i - 1]
        c = max(float(b.close), 1e-6)
        o = max(float(b.open), 1e-6)
        prev_c = max(float(prev.close), 1e-6)

        mom5 = math.log(c / max(float(enriched[i - 5].close), 1e-6))
        mom10 = math.log(c / max(float(enriched[i - 10].close), 1e-6))
        win_rets = [
            math.log(max(float(enriched[k].close), 1e-6) / max(float(enriched[k - 1].close), 1e-6))
            for k in range(i - 19, i + 1)
        ]
        m_r = sum(win_rets) / len(win_rets)
        vol20 = math.sqrt(sum((r - m_r) ** 2 for r in win_rets) / max(1, len(win_rets) - 1))

        rsi12 = float(b.rsi12 if b.rsi12 is not None else 50.0) / 100.0
        macd_h = float(b.macd_hist if b.macd_hist is not None else 0.0) / max(c * 0.01, 1e-4)
        r_gap = math.log(o / prev_c)
        r_body = math.log(c / o)
        vol_ma20 = sum(vols[i - 19 : i + 1]) / 20.0
        v_rel = math.log((vols[i] + 1.0) / (vol_ma20 + 1.0))

        # Strictly filter news <= b_dt (zero look-ahead!)
        w_start = b_dt - timedelta(days=lookback_days)
        win_news = [(pdt, pol) for pdt, pol in parsed_news if w_start <= pdt <= b_dt]
        assert all(pdt <= b_dt for pdt, _ in win_news), "CRITICAL: Backtest news leaked future info!"

        if win_news:
            news_covered += 1
            ws = [math.exp(-0.025 * max(0.0, (b_dt - pdt).total_seconds() / 3600.0)) for pdt, _ in win_news]
            w_sum = sum(ws)
            s_ext = sum(w * pol for w, (_, pol) in zip(ws, win_news)) / max(w_sum, 1e-6)
            bull_ratio = sum(1 for _, pol in win_news if pol > 0.05) / len(win_news)
            n_log = math.log(1.0 + len(win_news))
            d_ext = math.sqrt(
                sum(w * (pol - s_ext) ** 2 for w, (_, pol) in zip(ws, win_news)) / max(w_sum, 1e-6)
            )
        else:
            s_ext = 0.0
            bull_ratio = 0.5
            n_log = 0.0
            d_ext = 0.0

        fut_c = max(float(enriched[i + horizon_days].close), 1e-6)
        fwd_ret = math.log(fut_c / c)

        dates.append(str(b.time))
        X_in_all.append([mom5, mom10, vol20, rsi12, macd_h, r_gap, r_body, v_rel])
        X_ext_all.append([s_ext, n_log, bull_ratio, d_ext])
        X_inter_all.append([s_ext * vol20])

        # Compute explicit main fusion formula Z_total strictly <= bar_i for out-of-sample Platt calibration
        vol_history.append(vol20)
        sorted_vh = sorted(vol_history)
        med_vol = sorted_vh[len(sorted_vh) // 2] if sorted_vh else max(vol20, 0.01)
        vol_gate_i = max(0.55, min(1.15, med_vol / (vol20 + 1e-4)))
        tech_b = max(-0.6, min(0.6, (0.2 if macd_h > 0 else -0.2) + (0.15 if rsi12 < 0.35 else (-0.15 if rsi12 > 0.65 else 0.0))))
        z_in_i = 0.55 * (mom5 / (vol20 * math.sqrt(horizon_days) + 1e-4)) + 0.65 * tech_b
        i_ext_i = min(1.0, n_log / 2.2) * (0.4 + 0.6 * abs(s_ext)) if win_news else 0.0
        z_ext_i = 1.50 * (s_ext * i_ext_i) / (1.0 + d_ext)
        Z_formula_all.append(vol_gate_i * (z_in_i + z_ext_i))

        y_ret.append(fwd_ret)
        y_bin.append(1 if fwd_ret > 0 else 0)

    n_total = len(dates)
    # 3-fold strictly chronological purged expanding window splits (no shuffle, T+H label embargo!)
    # Every training sample i has label endpoint i + horizon_days <= va_s (zero label overlap with val!)
    cut1 = int(n_total * 0.50)
    cut2 = int(n_total * 0.67)
    cut3 = int(n_total * 0.83)
    fold_bounds = [
        (1, 0, max(10, cut1 - horizon_days), cut1, cut2),
        (2, 0, max(10, cut2 - horizon_days), cut2, cut3),
        (3, 0, max(10, cut3 - horizon_days), cut3, n_total),
    ]

    def _eval_modality(X_full: list[list[float]]) -> tuple[list[float], list[int], list[float], list[float], list[float]]:
        oof_probs: list[float] = []
        oof_y: list[int] = []
        oof_ret: list[float] = []
        fold_accs: list[float] = []
        last_w: list[float] = []

        for _f, tr_s, tr_e, va_s, va_e in fold_bounds:
            assert tr_e + horizon_days <= va_s, "CRITICAL: Training label horizon overlapped validation window!"
            X_tr_raw = X_full[tr_s:tr_e]
            y_tr = y_bin[tr_s:tr_e]
            X_va_raw = X_full[va_s:va_e]
            y_va = y_bin[va_s:va_e]
            r_va = y_ret[va_s:va_e]

            X_tr, X_va = _standardize_fit_transform(X_tr_raw, X_va_raw)
            w, b_val = _fit_l2_logistic(X_tr, y_tr)
            probs = _predict_proba(X_va, w, b_val)

            acc = sum(1 for p, yv in zip(probs, y_va) if (1 if p >= 0.5 else 0) == yv) / max(1, len(y_va))
            fold_accs.append(round(acc * 100.0, 1))
            oof_probs.extend(probs)
            oof_y.extend(y_va)
            oof_ret.extend(r_va)
            last_w = w

        return oof_probs, oof_y, oof_ret, fold_accs, last_w

    X_fusion_all = [a + b + c_i for a, b, c_i in zip(X_in_all, X_ext_all, X_inter_all)]

    p_in, y_oof, r_oof, acc_in_folds, _ = _eval_modality(X_in_all)
    p_ext, _, _, _, _ = _eval_modality(X_ext_all)
    p_fus, _, _, acc_fus_folds, w_fus = _eval_modality(X_fusion_all)

    # Independent out-of-sample Platt calibration of the explicit main fusion formula Z_total
    # (fit 1D Platt scaling strictly on each fold's purged training window, evaluate on val window)
    oof_raw_p: list[float] = []
    oof_cal_p: list[float] = []
    for _f, tr_s, tr_e, va_s, va_e in fold_bounds:
        assert tr_e + horizon_days <= va_s
        Z_tr = [[z] for z in Z_formula_all[tr_s:tr_e]]
        y_tr = y_bin[tr_s:tr_e]
        Z_va = [[z] for z in Z_formula_all[va_s:va_e]]
        Z_tr_s, Z_va_s = _standardize_fit_transform(Z_tr, Z_va)
        w_cal, b_cal = _fit_l2_logistic(Z_tr_s, y_tr)
        cal_probs = _predict_proba(Z_va_s, w_cal, b_cal)
        raw_probs = [_sigmoid(z[0]) for z in Z_va]
        oof_raw_p.extend(raw_probs)
        oof_cal_p.extend(cal_probs)

    raw_acc = sum(1 for p, yv in zip(oof_raw_p, y_oof) if (1 if p >= 0.5 else 0) == yv) / max(1, len(y_oof))
    cal_acc = sum(1 for p, yv in zip(oof_cal_p, y_oof) if (1 if p >= 0.5 else 0) == yv) / max(1, len(y_oof))
    raw_brier = sum((p - yv) ** 2 for p, yv in zip(oof_raw_p, y_oof)) / max(1, len(y_oof))
    cal_brier = sum((p - yv) ** 2 for p, yv in zip(oof_cal_p, y_oof)) / max(1, len(y_oof))
    raw_ece = _expected_calibration_error(y_oof, oof_raw_p)
    cal_ece = _expected_calibration_error(y_oof, oof_cal_p)
    val_period = f"{dates[fold_bounds[0][3]]} 至 {dates[fold_bounds[-1][4] - 1]}"
    brier_delta = cal_brier - raw_brier
    cal_summary = CalibrationSummary(
        eval_samples=len(y_oof),
        val_period=val_period,
        horizon_days=horizon_days,
        raw_accuracy_pct=round(raw_acc * 100.0, 1),
        raw_auc=round(_roc_auc(y_oof, oof_raw_p), 4),
        raw_brier=round(raw_brier, 4),
        raw_ece=raw_ece,
        cal_accuracy_pct=round(cal_acc * 100.0, 1),
        cal_auc=round(_roc_auc(y_oof, oof_cal_p), 4),
        cal_brier=round(cal_brier, 4),
        cal_ece=cal_ece,
        note=(
            f"在独立验证期（{val_period}，共 {len(y_oof)} 个样本、T+{horizon_days} 日）上，"
            f"经样本外 Platt 校准后 Brier 误差由 {raw_brier:.4f} 变为 {cal_brier:.4f}（{brier_delta:+.4f}），"
            f"期望校准误差 ECE 由 {raw_ece:.4f} 变为 {cal_ece:.4f}。"
        ),
    )

    def _pack_metrics(name: str, fset: str, fcnt: int, probs: list[float]) -> AblationGroupMetrics:
        acc = sum(1 for p, yv in zip(probs, y_oof) if (1 if p >= 0.5 else 0) == yv) / max(1, len(y_oof))
        brier = sum((p - yv) ** 2 for p, yv in zip(probs, y_oof)) / max(1, len(y_oof))
        return AblationGroupMetrics(
            name=name,
            feature_set=fset,
            feature_count=fcnt,
            accuracy_pct=round(acc * 100.0, 1),
            auc=round(_roc_auc(y_oof, probs), 4),
            rank_ic=round(_spearman_rank_ic(probs, r_oof), 4),
            brier_score=round(brier, 4),
        )

    m_in = _pack_metrics("仅场内盘面特征", "f_in (量价/指标/五维结构)", len(in_names), p_in)
    m_ext = _pack_metrics("仅场外新闻特征", "f_ext (纯文本情绪/热度/分歧)", len(ext_names), p_ext)
    m_fus = _pack_metrics(
        "场内外融合特征",
        "f_in + f_ext + 交互项",
        len(in_names) + len(ext_names) + len(inter_names),
        p_fus,
    )

    folds_out: list[RollingFoldInfo] = []
    for idx, (f_id, tr_s, tr_e, va_s, va_e) in enumerate(fold_bounds):
        folds_out.append(
            RollingFoldInfo(
                fold=f_id,
                train_start=dates[tr_s],
                train_end=dates[tr_e - 1],
                val_start=dates[va_s],
                val_end=dates[va_e - 1],
                train_size=tr_e - tr_s,
                val_size=va_e - va_s,
                fusion_acc_pct=acc_fus_folds[idx],
                onmarket_acc_pct=acc_in_folds[idx],
            )
        )

    all_names = in_names + ext_names + inter_names
    feat_rank = sorted(
        [
            FeatureImportanceItem(feature=fname, modality=mod, weight=round(w_val, 4))
            for (fname, mod), w_val in zip(all_names, w_fus)
        ],
        key=lambda x: abs(x.weight),
        reverse=True,
    )[:6]

    delta_acc = round(m_fus.accuracy_pct - m_in.accuracy_pct, 1)
    if news_covered < 5:
        conclusion = (
            f"当前数据库仅覆盖近 {news_covered} 个交易日的场外历史新闻，因此滚动测试期中新闻特征较稀疏；"
            f"融合模型样本外方向准确率为 {m_fus.accuracy_pct:.1f}%（仅场内 {m_in.accuracy_pct:.1f}%，RankIC {m_fus.rank_ic:+.3f}），"
            "随着每日定时抓取持续积累跨月新闻，场外特征增益将进一步显现。"
        )
    elif delta_acc >= 0:
        conclusion = (
            f"在严格按时间顺序的 3 轮扩展窗口验证中，场内外融合模型方向准确率达 {m_fus.accuracy_pct:.1f}%（较仅场内 {delta_acc:+.1f}%），"
            f"AUC {m_fus.auc:.3f}、RankIC {m_fus.rank_ic:+.3f}，验证了跨模态特征在无未来泄漏条件下的有效性。"
        )
    else:
        conclusion = (
            f"在 3 轮时间滚动验证中，融合模型方向准确率为 {m_fus.accuracy_pct:.1f}%（仅场内 {m_in.accuracy_pct:.1f}%），"
            f"RankIC 为 {m_fus.rank_ic:+.3f}；说明短期新闻稀疏或存在噪声时，需结合正则化与门控机制抑制过拟合。"
        )

    return RollingAblationResult(
        symbol=symbol,
        total_samples=n_total,
        news_covered_days=news_covered,
        horizon_days=horizon_days,
        split_protocol=f"3轮时间顺序扩展窗口（含 T+{horizon_days} 标签隔离带 Purge，禁止随机打乱，均值方差仅在训练集拟合）",
        zero_leakage_verified=True,
        groups=[m_in, m_ext, m_fus],
        folds=folds_out,
        top_features=feat_rank,
        calibration=cal_summary,
        conclusion=conclusion,
    )
