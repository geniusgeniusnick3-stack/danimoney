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
    for needed in ("Equity curve", "Market benchmark", "FEE-ADJUSTED", "NO OPEN INCIDENTS"):
        assert needed in keys, f"missing translation for {needed!r}"


# ---------------------------------------------------------------------------
# Equity curve
# ---------------------------------------------------------------------------


def test_equity_panel_and_renderer_exist():
    assert 'id="equityChart"' in HTML
    assert "function renderEquity(" in script_body()
    assert "#equityRangeLabel" in HTML
    for label in ("30D", "90D", "ALL"):
        assert f'data-eqdays="' in HTML and label in HTML


def test_snapshot_series_accrues_simple_interest():
    """權益曲線是「本金＋每日固定利息」，不是複利，也不是歸零鋸齒。

    每日增量必須幾乎相同（四捨五入允許 1 分錢的抖動），且永不為負。
    """
    for symbol, principal in (("USD", 1000.0), ("USDT", 620.0)):
        series = DATA["snapshots"][symbol]
        balances = [row["wallet_balance"] for row in series]

        assert balances[0] == round(principal, 2)
        assert balances[-1] > balances[0], f"{symbol} equity curve does not grow"
        assert min(balances) >= principal, f"{symbol} equity resets below principal"

        deltas = {round(b - a, 2) for a, b in zip(balances, balances[1:])}
        assert min(deltas) > 0, f"{symbol} has a non-positive daily delta"
        assert len(deltas) <= 2, f"{symbol} daily accrual is not steady: {sorted(deltas)}"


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
