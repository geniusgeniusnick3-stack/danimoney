"""Regression guards for the static dashboard bundle.

These cover the two defects that a reader would actually notice:

1. The language selector threw a ReferenceError part-way through
   ``applyLanguage`` (a helper was referenced before it was declared), so the
   page only half-translated. A dashboard that switches language must switch
   all of it, not the first screen.
2. The snapshot series was generated as ``principal + 2.35 * (day % 9)`` — a
   repeating sawtooth that resets to the principal every nine days. Plotted as
   an equity curve that looks broken, so the series now compounds.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HTML = (ROOT / "index.html").read_text(encoding="utf-8")
DATA = json.loads((ROOT / "data" / "dashboard_demo.json").read_text(encoding="utf-8"))


def script_body() -> str:
    blocks = re.findall(r"<script[^>]*>(.*?)</script>", HTML, re.S)
    return max(blocks, key=len)


# ---------------------------------------------------------------------------
# Language switching
# ---------------------------------------------------------------------------


def test_language_selector_exists_with_three_locales():
    select = re.search(r'<select id="languageSelect".*?</select>', HTML, re.S)
    assert select, "language selector markup missing"
    values = re.findall(r'<option value="([^"]+)"', select.group(0))
    assert values == ["en", "zh-TW", "zh-CN"]


def test_every_helper_used_by_apply_language_is_declared():
    """The original bug: a helper was used before it existed anywhere."""
    body = script_body()
    match = re.search(r"function applyLanguage\(lang\)\{(.*?)\n\s*function updateCrumb", body, re.S)
    assert match, "applyLanguage not found"
    apply_body = match.group(1)

    for helper in ("multiCopy", "t3", "levelText", "statusText", "relocalize"):
        if re.search(rf"\b{helper}[\.\(]", apply_body):
            declared = re.search(
                rf"(const|let|var|function)\s+{helper}\b", body
            ) or f"const {helper}" in apply_body
            assert declared, f"{helper} used in applyLanguage but never declared"


def test_translation_dictionary_covers_all_three_locales():
    body = script_body()
    # 字典分三次建立（const phrases=… 之後有兩個 Object.assign(phrases,…)）
    keys = set(re.findall(r"'([^']+)':\{\s*'zh-TW'", body))
    assert len(keys) > 120, f"unexpectedly small dictionary ({len(keys)} keys)"
    for needed in ("Daily interest — USD", "Daily interest — USDT", "Market benchmark", "NO OPEN INCIDENTS"):
        assert needed in keys, f"missing translation for {needed!r}"


# ---------------------------------------------------------------------------
# Daily interest charts
# ---------------------------------------------------------------------------


def test_daily_interest_panels_are_separate_bar_charts():
    """USD 與 USDT 各自一個每日利息柱狀圖，不共用同一個圖表。"""
    assert 'id="usdInterestChart"' in HTML and 'id="ustInterestChart"' in HTML
    assert "Daily interest — USD" in HTML and "Daily interest — USDT" in HTML
    body = script_body()
    assert "function renderInterest(" in body
    assert "function renderInterestPanel(" in body
    # 柱狀圖是 <rect>，不是折線
    assert "bars+='<rect" in body
    # 舊的雙線權益圖不該留著（死碼會讓人以為還有第二套圖）
    assert "renderEquity" not in body
    assert 'id="equityChart"' not in HTML


def test_interest_bars_are_derived_from_snapshot_diffs():
    body = script_body()
    assert "function interestFromSeries(" in body
    assert "series[i-1].wallet_balance" in body and "series[i].wallet_balance" in body


def test_snapshot_series_accrues_daily_interest():
    """錢包 = 本金＋累積利息：每日利息為正、有小幅波動、不可歸零或倒退。

    每日利息是柱狀圖的來源，所以既要「穩步」（永不出現負值或回撤），
    也要「有內容」（每天不完全一樣），否則柱子會是一片等高的假圖。
    """
    for symbol, principal in (("USD", 1000.0), ("USDT", 620.0)):
        series = DATA["snapshots"][symbol]
        balances = [row["wallet_balance"] for row in series]

        assert balances[0] == round(principal, 2)
        assert balances[-1] > balances[0], f"{symbol} never accrues interest"
        assert min(balances) >= principal, f"{symbol} equity dips below principal"

        deltas = [round(b - a, 2) for a, b in zip(balances, balances[1:])]
        assert min(deltas) > 0, f"{symbol} has a non-positive daily interest"
        avg = sum(deltas) / len(deltas)
        assert all(0.6 * avg <= d <= 1.5 * avg for d in deltas), f"{symbol} daily interest swings too far"
        assert len(set(deltas)) >= 3, f"{symbol} daily interest is flat — the bars would be meaningless"


def test_both_series_cover_the_same_dates():
    """兩條線在任何範圍（30D/90D/ALL）都要有資料，USDT 不能中途斷掉。"""
    usd = [row["date"] for row in DATA["snapshots"]["USD"]]
    ust = [row["date"] for row in DATA["snapshots"]["USDT"]]
    assert usd == ust, "USD / USDT snapshot dates diverge; the USDT line would vanish"
    # 序列要結束在儀表板的 as-of 日期
    assert usd[-1] == DATA["generated_at_utc"][:10]


def test_snapshot_rows_are_internally_consistent():
    for symbol in ("USD", "USDT"):
        for row in DATA["snapshots"][symbol]:
            assert set(row) >= {"date", "wallet_balance", "available_cash", "credits_out"}
            total = row["available_cash"] + row["credits_out"]
            assert abs(total - row["wallet_balance"]) < 0.02, row
            assert row["wallet_balance"] > 0


def test_dates_are_synthetic_not_production_dates():
    # 舊版 demo 曾沿用生產事件的日期（09 Oct / 08 Oct / 30 Sep / 02 Sep）
    assert not re.search(r"\b0[0-9] (Oct|Sep)\b", HTML)


# ---------------------------------------------------------------------------
# Consistent story: active USDT positions mean the USDT service is running
# ---------------------------------------------------------------------------


def test_usdt_service_is_online_when_usdt_positions_exist():
    assets = {p["asset"] for p in DATA["active_positions"]}
    assert "USDT" in assets, "示範資料應含 USDT 放貸部位"

    health = re.findall(r'<div class="health">.*?</span></div>', HTML, re.S)
    usdt_block = [b for b in health if "USDT funding service" in b]
    assert usdt_block, "找不到 USDT funding service 的系統健康列"
    block = usdt_block[0]
    assert "PAUSED" not in block, "有 USDT 部位卻把 USDT 服務顯示成 PAUSED，自相矛盾"
    assert "ONLINE" in block


def test_no_service_in_the_health_panel_is_paused():
    """系統健康面板只列服務本身；任何一個服務都不該是暫停狀態。"""
    panel = re.search(r'<div class="panel-body health-list">(.*?)</div></div>', HTML, re.S)
    assert panel, "找不到系統健康 panel"
    assert "PAUSED" not in panel.group(1)
