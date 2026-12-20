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


# ---------------------------------------------------------------------------
# Cross-page consistency: the same money must not appear as two numbers
# ---------------------------------------------------------------------------

HIST = json.loads((ROOT / "data" / "dashboard_history.json").read_text(encoding="utf-8"))


def _daily_interest(series):
    return {
        row["date"]: round(b["wallet_balance"] - a["wallet_balance"], 2)
        for a, b in zip(series, series[1:])
        for row in [b]
    }


def test_earnings_tab_equals_interest_chart_total():
    """收益分頁的近 30 天淨利息，必須等於首頁柱狀圖 30D 的合計。"""
    daily = DATA["daily_earnings"]
    tab_total = round(sum(row["usd_net"] + row["ust_net"] for row in daily), 2)

    chart_total = 0.0
    for symbol in ("USD", "USDT"):
        series = DATA["snapshots"][symbol]
        deltas = _daily_interest(series)
        chart_total += sum(deltas[d["date"]] for d in daily)
    assert abs(tab_total - round(chart_total, 2)) <= 0.02, (
        f"收益分頁 {tab_total} 與柱狀圖 {round(chart_total, 2)} 對不上"
    )


def test_earnings_tab_starts_at_the_chart_tail():
    """收益分頁的日期必須是快照的最後 30 天，不能停留在別的月份。"""
    assert DATA["daily_earnings"][-1]["date"] == DATA["snapshots"]["USD"][-1]["date"]
    assert len(DATA["daily_earnings"]) == 30


def test_history_earnings_ledger_matches_snapshots():
    """歷史帳本每筆：金額＝該資產當日利息，餘額＝該資產當日錢包。"""
    deltas = {s: _daily_interest(DATA["snapshots"][s]) for s in ("USD", "USDT")}
    wallets = {s: {r["date"]: r["wallet_balance"] for r in DATA["snapshots"][s]} for s in ("USD", "USDT")}

    for row in HIST["earnings"]:
        day, asset = row["date"][:10], row["asset"]
        assert abs(row["amount"] - deltas[asset][day]) <= 0.02, row
        assert abs(row["balance"] - wallets[asset][day]) <= 0.02, row


def test_active_positions_add_up_to_credited_funds():
    """已借出部位的合計＝快照裡的 credits_out，指標數字才有依據。"""
    for asset in ("USD", "USDT"):
        total = round(sum(p["amount"] for p in DATA["active_positions"] if p["asset"] == asset), 2)
        latest = DATA["snapshots"][asset][-1]["credits_out"]
        assert abs(total - latest) <= 0.02, f"{asset} 部位合計 {total} ≠ credits_out {latest}"

        implied = sum(p["amount"] * p["rate_daily"] for p in DATA["active_positions"] if p["asset"] == asset)
        actual = _daily_interest(DATA["snapshots"][asset])[DATA["snapshots"][asset][-1]["date"]]
        assert abs(implied - actual) <= 0.02, f"{asset} 部位利率推算出 {implied:.3f}/日，實際 {actual}/日"


def test_placement_and_market_rates_are_live_plausible():
    """日利率要落在放貸市場的合理區間；年化不得出現 700% 這種數字。"""
    for row in HIST["placements"]:
        annual = row["rate_daily"] * 365
        assert 0.02 <= annual <= 0.20, f"{row['id']} 年化 {annual:.1%} 不合理"

    for sym, stat in DATA["market"].items():
        assert abs(stat["frr_daily_pct"] * 365 * 100 - stat["frr_apr_pct"]) < 0.05, (
            f"{sym} 的日利率與年化不一致"
        )


def test_history_bundle_is_not_stale():
    """頁面載入的是 dashboard_history.js；只更新 .json 會讓畫面上是舊數字。"""
    js = (ROOT / "data" / "dashboard_history.js").read_text(encoding="utf-8")
    payload = js[js.index("{"): js.rindex("}") + 1]
    assert json.loads(payload) == HIST, "dashboard_history.js 與 .json 不同步（畫面會顯示舊資料）"


def test_history_ledger_covers_the_earnings_window():
    """帳本要涵蓋收益分頁的 30 天，否則兩個分頁講的是不同時間。"""
    first, last = HIST["earnings"][0]["date"][:10], HIST["earnings"][-1]["date"][:10]
    assert last == DATA["snapshots"]["USD"][-1]["date"]
    assert first <= DATA["daily_earnings"][0]["date"]


def test_history_script_version_tracks_the_data_date():
    """快取破除：data 換日期就要改 ?v=，否則瀏覽器會拿舊帳本。

    版本字串只要以資料日期開頭即可（可再加後綴，例如 20260407b）。
    """
    m = re.search(r'dashboard_history\.js\?v=([A-Za-z0-9\-]+)', HTML)
    assert m, "找不到 dashboard_history.js 的版本參數"
    stamp = m.group(1)
    data_date = HIST["generated_at_utc"][:10].replace("-", "")
    assert stamp.startswith(data_date), f"帳本日期 {data_date} 但版本是 {stamp}"


def test_placement_rows_have_the_columns_the_table_renders():
    """表格會讀 annualized_return_pct / actual_lending_time，缺了就整欄變「—」。"""
    for row in HIST["placements"]:
        assert row.get("annualized_return_pct") is not None, row["id"]
        assert row.get("actual_lending_time") not in (None, ""), row["id"]
        assert abs(row["annualized_return_pct"] - row["rate_daily"] * 365 * 100) < 0.01


# ---------------------------------------------------------------------------
# 語言切換：以文字節點套字典，不再靠 selector 白名單
# ---------------------------------------------------------------------------

def _phrases_keys() -> set[str]:
    """把 index.html 裡 phrases 字典的所有英文鍵收集起來。"""
    keys = set(re.findall(r"'([^']{2,200})':\s*\{\s*'zh-TW':", HTML))
    for block in re.findall(r"Object\.assign\(phrases,\{(.*?)\}\);", HTML, re.S):
        keys |= set(re.findall(r"'([^']{2,200})':\s*\{\s*'zh-TW':", block))
    return keys


def test_translate_helpers_always_receive_three_locales():
    """L()/t3() 必須三語都給；少給一個，切到那個語言就會顯示 undefined。

    2026-12-21 實測抓到：renderMarket 的兩行只給兩參數 → zh-CN 整列出現 undefined。
    """
    two_arg = re.findall(r"(?:[^A-Za-z])(?:L|t3)\('[^']*','[^']*'\)", HTML)
    assert not two_arg, f"這幾處只給兩個語言：{two_arg[:5]}"


def test_language_is_applied_by_walking_text_nodes():
    """切換語言要有一層「文字節點 → 字典」的通用套用；selector 白名單不再是唯一機制。

    map/arrays 仍存在（處理語意鍵），但白名單的破口是：任何沒列進去的元素永遠
    停在英文（例：各頁右上角 .asof 的 EVIDENCE／ACCOUNTING VIEW／PIPELINE、
    生命週期卡片內文）。走訪層就是補這個洞，兩者並存。
    """
    body = script_body()
    for fn in ("localizeTree", "restoreTree", "localizeValue"):
        assert f"function {fn}(" in body, f"缺 {fn}()：又回到 selector 白名單寫法了"
    assert "document.createTreeWalker" in body, "沒有走訪文字節點"
    assert "MutationObserver" in body, "動態渲染後沒有重新套用翻譯"
    # 切回 en 要先還原原文，否則會殘留中文
    assert re.search(r"applyLanguage\(lang\)\{[^}]*restoreTree\(\)", body), "切回 en 沒有還原原文"
    assert re.search(r"function relocalize\(\)\{.*?localizeTree\(document\.body\)", body, re.S), "relocalize 沒有收尾套用翻譯"


# 靜態標記中允許保留的英文字（識別碼／品牌／交易所名詞／貨幣代碼）
_ALLOWED_TOKEN = re.compile(
    r"DEMO-[A-Z0-9-]+|PLAN_[A-Z]+|demo_feed\.log|BITFINEX|FRR|USDT?|fUSD|fUST|FUSD|FUST|"
    r"UTC(\+08:00)?|API|ID|FEE-ADJUSTED|NET|LEDGER|OPS|EN|v0\.\d|YC|"
    r"Funding Operations|FUNDING"
)
_RULE_PATTERNS = [
    re.compile(r"^\d+d \d+h$"),
    re.compile(r"^\d+ (ACTIVE|POSITIONS?|PLACEMENTS|EARNINGS|RECORDS?)$"),
    re.compile(r"^\d{1,2} [A-Z]{3}( \d{4})?$"),
    re.compile(r"^\d{1,2} [A-Z]{3} — \d{1,2} [A-Z]{3}$"),
    re.compile(r"^\d{1,2} [A-Z][a-z]{2} \d{4} · \d{2}:\d{2}:\d{2} UTC$"),
    re.compile(r"^\d{1,2} [A-Z][a-z]{2} · \d{2}:\d{2}:\d{2}$"),
    re.compile(r"^\d+ (days?|active positions?)$"),
    re.compile(r"^[A-Z][A-Z0-9_]*( / [A-Z][A-Z0-9_]*)*$"),
    re.compile(r"^\d+ records$"),
    re.compile(r"^CLOSED( \((used|expired)\))?$"),
    re.compile(r"^Demo trade ID · .+$"),
    re.compile(r"^.+ · Taipei time$"),
]


def _multi_copy_values() -> set[str]:
    """multiCopy 的三語字串（放貸部位面板標題／表頭）也是即時覆寫的來源。"""
    block = re.search(r"const multiCopy=\{(.*?)\}\[lang\]", HTML, re.S)
    assert block, "找不到 multiCopy"
    return set(re.findall(r":'([^']{2,200})'", block.group(1)))


def _i18n_en_values() -> set[str]:
    """I18N['en'] 的值＝用 map/arrays 逐元素指定的英文；這些也算「有中文」。"""
    block = re.search(r"'en':\{(.*?)\},\s*'zh-TW'", HTML, re.S)
    assert block, "找不到 I18N['en']"
    return set(re.findall(r":'([^']{2,200})'", block.group(1)))


def test_static_markup_has_no_untranslated_english_copy():
    """靜態 HTML 裡每一段看得到的英文，都必須查得到中文（或屬識別碼）。

    這是「切語言不能只翻一半」的機器化契約：以前靠人工逐頁目視，
    結果 EVIDENCE／ACCOUNTING VIEW／PIPELINE／側欄標語整批漏掉。
    """
    keys = _phrases_keys() | _i18n_en_values() | _multi_copy_values()
    keys_upper = {k.upper() for k in keys}
    from html.parser import HTMLParser

    class Leaves(HTMLParser):
        def __init__(self):
            super().__init__()
            self.skip = 0
            self.items: list[str] = []

        def handle_starttag(self, tag, attrs):
            if tag in ("script", "style", "noscript"):
                self.skip += 1

        def handle_endtag(self, tag):
            if tag in ("script", "style", "noscript") and self.skip:
                self.skip -= 1

        def handle_data(self, data):
            if not self.skip:
                text = data.strip()
                if text:
                    self.items.append(text)

    parser = Leaves()
    parser.feed(HTML)
    missing = []
    for text in parser.items:
        if not re.search(r"[A-Za-z]{3,}", text):
            continue
        if text in keys or text in {"Funding Operations — Portfolio Dashboard"}:
            continue
        if text.upper() in keys_upper:
            continue
        if any(p.match(text) for p in _RULE_PATTERNS):
            continue
        stripped = _ALLOWED_TOKEN.sub(" ", text)
        stripped = re.sub(r"[^A-Za-z]", " ", stripped)
        leftovers = re.findall(r"[A-Za-z]{3,}", stripped)
        if leftovers:
            missing.append((text[:60], leftovers))
    assert not missing, f"這些靜態英文字沒有中文翻譯：{missing[:8]}"


def test_language_switch_always_restores_english_first():
    """每一次切語言都要先還原英文原文，不能只有切回 `en` 才還原。

    只綁 `en` 的實測後果：zh-TW → zh-CN 時，節點上還留著繁中譯文，
    `localizeNode` 的「已是我們寫入的譯文就跳過」判斷會把它當成已套用，
    於是簡中模式整段顯示繁中（2026-12-21 外部審查抓到；瀏覽器實測
    lifecycle 仍出現「證據」「示範」「信心度」）。
    """
    body = script_body()
    start = body.index("function applyLanguage(lang){")
    head = body[start : start + 600]
    assert "restoreTree()" in head, "applyLanguage 沒有在開頭還原英文原文"
    assert "if(lang==='en')restoreTree()" not in body, "restoreTree 又被綁回 en，zh-TW→zh-CN 會留繁中"


def test_localisation_rules_hold_no_hardcoded_chinese():
    """規則函式本體不得出現中文字面值：所有中文都要經 RULE_W／rw() 分繁簡。

    2026-12-21 外部審查連兩輪抓到同一家族：規則裡直接寫死繁中字串
    （`台北時間`、`示範交易 ID`），簡中模式就露出繁體字。修法是把它們搬進
    `RULE_W` 的 zh-TW／zh-CN 兩欄，並用這條測試釘住「函式本體零中文」。
    """
    body = script_body()
    for fn, nxt in (("function cnYMD(", "function localizeValue("),
                    ("function localizeValue(", "function localizeNode(")):
        seg = body[body.index(fn) : body.index(nxt)]
        cjk = set(re.findall(r"[\u4e00-\u9fff]", seg))
        assert not cjk, f"{fn} 內有中文字面值：{''.join(sorted(cjk))}"
    for key in ("day", "hour", "active", "pos", "tpe", "tradeId", "y", "mo", "dy"):
        assert f"{key}:{{'zh-TW'" in body, f"RULE_W 缺 {key}"
        assert f"{key}:{{'zh-TW'" in body and "'zh-CN'" in body, "RULE_W 缺 zh-CN 欄"


# 由 zhconv 對本檔字典的 zh-TW 值轉簡推導出來的「轉簡會變」字集。
# 只涵蓋本檔實際用到的字；新增字典條目若用到別的字，這張表要一起補。
TRAD_ONLY = set(
    "來個僅儀別動務區單圍圖執報場實寫尋對帳彙後態戶掛擋據擬數時暫會欄權歷沒淨準灣為無營狀現環產筆範紀細結統維線總"
    "脫與處視計語說證讀貸費資軸連週運過錄錢鏈開間際預額類顯餘驗麼點"
)


def test_zh_cn_dictionary_values_are_simplified():
    """字典的 zh-CN 值不得混入繁體字。

    實測案例（2026-12-21 第三輪外部審查）：`'UTC+08:00'` 的 zh-CN 寫成
    「台灣时间」，切到簡中時頂欄就露出「灣」。這類錯誤靠人眼掃不到，
    因為同一條目的繁中欄是正確的。`台`／`臺` 屬異體用法，兩邊都允許，故不列入。
    """
    pairs = re.findall(r"'zh-TW'\s*:\s*'([^']*)'\s*,\s*'zh-CN'\s*:\s*'([^']*)'", HTML)
    assert len(pairs) > 120, f"只找到 {len(pairs)} 條雙語字串，字典結構可能被改掉"
    offenders = [(tw, cn, "".join(sorted(set(cn) & TRAD_ONLY))) for tw, cn in pairs if set(cn) & TRAD_ONLY]
    assert not offenders, f"zh-CN 值含繁體字：{offenders[:5]}"
