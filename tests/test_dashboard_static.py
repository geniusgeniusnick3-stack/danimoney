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


# 繁→簡的一對一字表（3289 組），由 zhconv 掃過 BMP 全字集產生，只留「來回轉換穩定」的字
# （所以 著／乾／台／隻／藉 這類歧義字不在表內）。內嵌是為了讓 CI 不必安裝第三方套件。
_TRAD_CHARS = (
    "丟並亂亙亞佇佔來侖侶俁俓俔俠俥倀倆倈倉個們倫倲偉偑側偵偽傌傑傖傘備傭傯傳傴債傷傾僂僅僉僑僕僤僥僨僱價儀儂億儈儉儎儐儔儕償儣優儭儲儷儸儺儻儼兇兌兒兗內兩冊"
    "冪凍凙凜凱別刪剄則剎剗剛剝剮剴創剾劃劇劉劊劌劍劏劑劚勁勑動務勝勞勢勣勩勱勳勵勸勻匭匯匱區協卻厙厭厲厴參叄叢吒吳吶呂咼員哯唄唓唚問啞啟啢喎喚喪喬單喲嗆嗇嗊"
    "嗎嗚嗩嗰嗶嗹嘆嘍嘓嘔嘖嘗嘜嘪嘮嘯嘰嘳嘵嘸嘺嘽噅噓噚噝噞噠噥噦噯噲噴噸嚀嚇嚌嚕嚛嚦嚧嚨嚲嚳嚴嚶嚽囀囁囂囃囅囈囉囑囒囪圇國圍園圓圖團圞埡埨埬執堅堊堖堚堝堯報"
    "場塊塋塏塒塗塢塵塸塹塿墊墜墠墮墲墳墶墾壇壈壋壎壓壗壘壙壚壞壟壠壢壣壩壪壯壺壼壽夠夢夥夾奐奧奩奪奮奼妝姍娙娛婁婡婦婭媈媧媯媰媼媽嫋嫗嫵嫻嫿嬃嬇嬈嬋嬌嬙嬡嬣"
    "嬤嬦嬪嬰嬸嬻孄孆孇孋孌孎孫學孻孾孿宮寠寢實寧審寫寬寵寶將專尋對導尷屆屍屓屜屢層屨屩屬岡峴島峽崍崗崢崬嵐嵼嵽嵾嶁嶄嶇嶈嶔嶗嶘嶠嶢嶧嶨嶮嶸嶹嶺嶼嶽巊巋巒巔巖"
    "巗巘巠巰巹帥師帳帶幀幃幓幗幘幝幟幣幩幫幬幹幾庫廁廂廄廈廎廚廝廞廟廠廡廢廣廧廩廬廳弒弳張強彃彄彈彌彎彠彥彲後徑從徠復徵徹徿恆恥悅悞悵悶悽惡惱惲惻愛愜愨愴愷"
    "愻愾慄態慍慘慚慟慣慪慫慮慳慶慺憂憊憍憐憑憒憖憚憢憤憫憮憲憶憸憹懀懇應懌懍懎懟懣懤懧懨懲懶懷懸懺懼懾戀戇戔戧戩戰戱戲戶拋挩挾捫掃掄掆掗掙掚掛採揀揚換揮揯損"
    "搖搗搵搶摋摐摑摜摟摯摳摶摻撈撊撏撐撓撝撟撣撥撧撫撲撳撻撾撿擁擄擇擊擋擓擔據擟擠擥擫擬擯擰擱擲擴擷擺擻擼擽擾攄攆攋攏攔攖攙攛攜攝攢攣攤攪攬敓敗敘敵數斂斃斅"
    "斆斕斬斷斸於時晉晛晝暈暉暐暘暢暫暱曄曇曉曊曖曠曥曨曬書會朥朧東柵桱梔梖梘梜條梟梲棄棖棗棟棡棧棲棶椏椲楇楊楓楨業極榪榮榲榿構槍槓槤槧槨槫槮槳槶槼樁樂樅樓標"
    "樞樠樢樣樤樧樫樳樸樹樺樿橈橋機橢橫橯檁檉檔檜檟檢檣檭檮檳檵檸檻櫃櫅櫍櫓櫚櫛櫝櫞櫟櫠櫥櫧櫨櫪櫫櫬櫱櫳櫸櫻欄欇權欍欏欐欑欒欓欖欘欞欽歐歟歡歲歷歸歿殘殞殢殤殨"
    "殫殮殯殰殲殺殼毀毆毊毿氈氌氣氫氬氭氳汙決沒況洩洶浹浿涇涗涼淚淥淨淪淵淶淺渙減渢渦測渾湊湋湞湧湯溈準溝溡溫溮溳溼滄滅滌滎滬滯滲滷滸滻滾滿漁漊漍漚漢漣漬漲漵"
    "漸漿潁潑潔潕潚潛潣潤潯潰潷潿澀澅澆澇澗澠澤澦澩澫澬澮澱澾濁濃濄濆濘濚濜濟濤濧濫濰濱濺濼濾濿瀂瀃瀅瀆瀇瀉瀏瀕瀘瀝瀟瀠瀦瀧瀨瀲瀾灃灄灍灑灒灘灙灝灠灡灣灤灩災"
    "為烏烴無煇煉煒煙煢煥煩煬煱熂熅熉熌熒熓熗熚熡熰熱熲熾燀燁燈燉燒燖燙燜營燦燭燴燶燻燼燾爃爄爇爍爐爖爛爥爧爭爺爾牆牘牽犖犛犞犢犧狀狹狽猌猙猶猻獁獄獅獊獎獨獩"
    "獪獫獮獰獱獲獵獷獸獺獻獼玀玁珼現琺琿瑋瑒瑣瑤瑩瑪瑲瑻瑽璉璊璕璗璝璡璣璦璫璯環璵璸璼璽璾瓄瓅瓊瓏瓔瓕瓚瓛甌甕產畝畢畫異當畼疇疊痙痮痲痺痾瘂瘋瘍瘓瘞瘡瘧瘮瘱"
    "瘲瘻療癆癇癉癐癘癟癢癤癧癩癬癭癮癰癱癲發皚皟皰皸皺盜盞盡監盤盧盨眝眥眾睍睜睞睪瞘瞜瞞瞤瞶瞼矉矑矓矚矯矽硜硤硨硯碙碩碭碸確碼碽磑磚磠磣磧磯磽磾礄礆礎礐礒礙"
    "礦礪礫礬礮礱祿禍禎禕禡禪禮禰禱禿秈稅稈稏稜稟種稱穇穌積穎穠穡穢穩穭窩窪窮窯窵窶窺竄竅竇竊竚竱競筆筍筧筴箋箏節範築篋篔篘篠篢篤篩篳篸簀簂簍簞簡簢簣簫簷簹簾"
    "籃籅籋籌籔籙籛籜籟籠籤籩籪籬籮籲粵糝糞糧糲糴糶糹糺糾紀紂紃約紅紆紇紈紉紋納紐紓純紕紖紗紘紙級紛紜紝紞紟紡紬細紱紲紳紵紹紺紼紿絀絁終組絅絆絍絎結絕絙絛絝絞"
    "絡絢絥給絧絨絪絰統絲絳絹絺綀綁綃綄綆綇綈綋綌綎綏綐經綖綜綝綞綟綠綡綢綣綧綪綬維綯綰綱網綴綸綹綺綻綽綾綿緄緇緊緋緍緒緓緗緘緙線緝緞緟締緡緣緤緦編緩緬緮緯緰"
    "緱緲練緶緷緸緹縈縉縊縋縍縎縐縑縕縗縛縝縞縟縣縫縬縭縮縯縰縱縲縳縵縶縷縸縹縺總績繂繃繅繆繈繏繐繒繓織繕繚繞繟繡繢繨繩繪繬繭繯繰繳繶繷繸繹繻繼繽繾繿纁纆纇纈"
    "纊續纏纓纕纖纗纘纚纜缽罃罌罰罵罷羅羆羈羋羥羨義羵羶習翬翹翽耬耮聖聞聯聰聲聳聵聶職聹聻聽聾肅脅脈脛脥脫脹腎腖腡腦腪腫腳腸膃膕膚膞膠膢膩膹膽膾膿臉臍臏臗臘臚"
    "臠臢臥臨臺與興舉舊艙艣艤艦艫艱芻茲荊莊莖莢莧菕華萇萊萬萴萵葉葒葝葤葦葷蒍蒔蒕蒞蒭蒼蓀蓋蓧蓮蓯蓴蓽蔄蔞蔣蔥蔦蔭蔯蕁蕆蕎蕒蕕蕘蕝蕢蕩蕪蕭蕳蕷蕽薀薆薈薊薌薔薘"
    "薟薦薩薳薴薵薺藍藎藝藥藪藭藶藷藹藺蘀蘄蘆蘇蘊蘋蘚蘞蘟蘢蘭蘺蘿虆虉處虛虜號虧虯蛺蛻蜆蝀蝕蝟蝦蝨蝸螄螞螢螮螻螿蟂蟄蟈蟎蟘蟜蟣蟬蟯蟲蟳蟶蟻蠀蠁蠅蠆蠍蠐蠑蠔蠙蠟"
    "蠣蠦蠨蠱蠶蠻蠾術衛衝袞補裝裡褌褘褲褳褸褻襀襉襏襓襖襗襘襝襠襤襪襯襰襲襴襵見覎規覓視覘覛覡覥覦親覬覯覲覷覹覺覼覽覿觀觴觶觸訁訂訃計訊訌討訏訐訑訒訓訕訖託記"
    "訛訜訝訞訟訢訣訥訨訩訪設許訴訶診詀詁詆詊詎詐詑詒詓詔評詖詗詘詛詝詞詠詡詢詣試詩詪詫詬詭詮詰話該詳詵詷詼詿誂誄誅誆誇誋認誑誒誕誘誚語誠誡誣誤誥誦誨說誫誰課"
    "誳誴誶誷誹誺誼誾調諂諄談諉請諍諏諑諒諓論諗諛諜諝諞諟諡諢諣諤諥諦諧諫諭諮諯諰諱諲諳諴諶諷諸諺諼諾謀謁謂謄謅謆謉謊謎謏謐謔謖謗謙講謝謠謨謫謬謯謱謳謸謹謾譁"
    "譂譅譆證譊譎譏譑譓譖識譙譚譜譞譨譫譯議譴護譸譼譽譾讀讅變讋讌讎讒讓讕讖讜讞豈豎豐豔豬豵豶貓貗貙貝貞貟負財貢貧貨販貪貫責貯貰貲貳貴貶買貸貺費貼貽貿賀賁賂賃"
    "賄賅資賈賊賑賒賓賕賙賚賜賝賞賟賠賡賢賣賤賦賧質賭賰賴賵賺賻購賽賾贃贄贅贇贈贉贊贍贏贐贑贓贔贖贗贚贛赬趕趙趨趲跡踐踴蹌蹔蹕蹠蹣蹤蹳蹺蹻躂躉躊躋躍躎躑躒躓躕"
    "躘躚躝躡躥躦躪軀軉車軋軌軍軏軑軒軔軕軗軛軜軝軟軤軨軫軬軲軷軸軹軺軻軼軾軿較輄輅輇輈載輊輋輒輔輕輖輗輛輜輝輞輟輢輥輦輨輩輪輬輮輯輳輶輷輸輻輾輿轀轂轄轅轆轇"
    "轉轊轍轎轐轔轗轟轠轡轢轣轤辦辭辮辯農逕這連進遊運過達違遙遜遞遠適遱遲遷選遺遼邁還邇邊邏邐郟郵鄆鄉鄒鄔鄖鄟鄧鄩鄭鄰鄲鄳鄴鄶鄺酇酈醃醜醞醟醫醬醯醱醲醶釀釁釃"
    "釅釋釐釒釓釔釕釗釘釙釚針釟釣釤釧釨釩釲釳釴釵釷釹釺釾釿鈀鈃鈄鈆鈇鈉鈋鈍鈐鈑鈒鈔鈕鈖鈗鈛鈞鈠鈣鈥鈦鈧鈮鈯鈰鈲鈳鈴鈷鈸鈹鈺鈽鈾鈿鉀鉁鉈鉉鉊鉋鉍鉑鉔鉕鉗鉚鉛鉝"
    "鉞鉠鉤鉥鉦鉧鉨鉬鉭鉮鉲鉳鉶鉷鉸鉺鉻鉽鉾鉿銀銁銂銃銅銈銊銍銏銑銓銖銘銚銛銜銠銣銥銦銨銩銪銫銬銱銳銶銷銻銼鋁鋂鋃鋅鋇鋉鋌鋏鋐鋒鋗鋙鋝鋟鋠鋣鋤鋥鋦鋨鋩鋪鋮鋯鋰"
    "鋱鋶鋸鋹鋼錀錁錂錄錆錈錏錐錒錕錘錙錚錛錜錝錞錟錠錡錢錤錥錦錨錩錫錮錯錳錸錼錽鍁鍃鍄鍅鍆鍇鍈鍉鍋鍍鍒鍔鍘鍚鍛鍠鍤鍥鍩鍬鍭鍮鍰鍵鍶鍺鍾鎂鎈鎊鎍鎓鎔鎖鎘鎙鎛鎝"
    "鎞鎡鎢鎣鎦鎧鎩鎪鎬鎮鎯鎰鎳鎵鎶鎷鏃鏆鏈鏉鏌鏍鏏鏐鏑鏗鏘鏚鏜鏝鏞鏟鏡鏢鏤鏥鏦鏨鏰鏵鏷鏹鏺鏻鏽鏾鐃鐄鐇鐈鐋鐍鐎鐏鐐鐒鐓鐔鐙鐠鐥鐧鐨鐩鐪鐫鐮鐯鐲鐳鐵鐶鐸鐺鐼鐽"
    "鐿鑀鑄鑉鑊鑌鑑鑔鑕鑞鑠鑣鑥鑪鑭鑰鑱鑲鑴鑷鑹鑼鑽鑾鑿钁钂長門閂閃閆閈閉開閌閍閎閏閐閒間閔閗閘閝閞閡閣閥閨閩閫閬閭閱閵閶閹閻閼閽閾閿闃闈闉闊闋闌闍闐闑闒闓闔"
    "闕闖關闞闠闡闢闤闥陘陝陣陰陳陸陽隉隊階隑隕際隤隨險隮隯隱隴隸雋雖雙雛雜雞離難雲電霢霣霧霼霽靂靄靆靈靉靚靜靝靦靧靨鞀鞏鞝鞽鞾韁韃韉韋韌韍韓韙韚韛韜韝韞韠韻"
    "響頁頂頃項順頇須頊頌頍頎頏預頑頒頓頔頗領頜頠頡頤頦頫頭頮頰頲頴頵頷頸頹頻顂顃顅顆題額顎顏顒顓顗願顙顛類顢顣顥顧顫顬顯顰顱顳顴風颭颮颯颰颶颷颸颺颻颼颾飀飄"
    "飆飈飋飛飠飢飣飥飦飩飪飫飭飯飲飴飵飶飼飽飾飿餃餄餅餈餉養餌餎餏餑餒餓餔餕餖餗餘餚餛餜餞餡餦餧館餪餫餭餱餳餵餶餷餸餺餼餾餿饁饃饅饈饉饊饋饌饒饗饘饜饞饟饠饢"
    "馬馭馮馯馱馳馴馹馼駁駃駉駊駎駐駑駒駓駔駕駘駙駚駛駝駞駟駢駤駧駩駪駫駭駰駱駶駸駻駼駿騁騂騃騄騅騉騊騌騍騎騏騑騔騖騙騚騜騝騞騟騠騤騧騪騫騭騮騰騱騴騵騶騷騸騻"
    "騼騾驀驁驂驃驄驅驊驋驌驍驎驏驓驕驗驙驚驛驟驢驤驥驦驨驪驫骯髏髒體髕髖鬖鬠鬢鬥鬧鬩鬮鬱鬹魎魘魚魛魟魢魥魦魨魯魴魵魷魺魽鮀鮁鮃鮄鮅鮆鮈鮊鮋鮍鮐鮑鮒鮓鮚鮜鮞鮟"
    "鮠鮡鮣鮤鮦鮪鮫鮭鮮鮯鮰鮳鮵鮶鮸鮺鮿鯀鯁鯄鯆鯇鯉鯊鯒鯔鯕鯖鯗鯛鯝鯞鯡鯢鯤鯧鯨鯪鯫鯬鯰鯱鯴鯶鯷鯻鯽鯾鯿鰁鰂鰃鰆鰈鰉鰊鰋鰌鰍鰏鰑鰒鰓鰕鰜鰟鰠鰣鰤鰥鰦鰧鰨鰩鰫鰭"
    "鰮鰱鰲鰳鰵鰶鰷鰹鰺鰻鰼鰽鰾鱀鱂鱄鱅鱆鱇鱈鱉鱊鱒鱔鱖鱗鱘鱚鱝鱟鱠鱢鱣鱤鱧鱨鱭鱮鱯鱲鱷鱸鱺鳥鳧鳩鳲鳳鳴鳶鳷鳼鳽鳾鴀鴃鴅鴆鴇鴉鴐鴒鴔鴕鴗鴛鴜鴝鴞鴟鴣鴥鴦鴨鴮鴯"
    "鴰鴲鴳鴴鴷鴻鴽鴿鵁鵂鵃鵊鵏鵐鵑鵒鵓鵚鵜鵝鵟鵠鵡鵧鵩鵪鵫鵬鵮鵯鵲鵷鵾鶄鶇鶉鶊鶌鶒鶓鶖鶗鶘鶚鶠鶡鶥鶦鶩鶪鶬鶭鶯鶰鶱鶲鶴鶹鶺鶻鶼鷀鷁鷂鷅鷉鷊鷐鷓鷔鷖鷗鷙鷚鷟鷣"
    "鷤鷥鷦鷨鷩鷫鷭鷯鷲鷳鷷鷸鷹鷺鷽鷿鸂鸇鸊鸋鸌鸏鸑鸕鸗鸘鸚鸛鸝鸞鹹鹺鹼鹽麗麥麨麩麬麲麳麷麼黃黌點黨黲黴黶黷黽黿鼂鼉鼴齊齋齎齏齒齔齕齗齘齙齜齟齠齡齦齧齩齪齬齭"
    "齮齯齰齲齴齷齼齾龍龎龐龑龓龔龕龜龭龯鿁鿐鿓"
)
_SIMP_CHARS = (
    "丢并乱亘亚伫占来仑侣俣𠇹伣侠伡伥俩俫仓个们伦㑈伟㐽侧侦伪㐷杰伧伞备佣偬传伛债伤倾偻仅佥侨仆𫢸侥偾雇价仪侬亿侩俭傤傧俦侪偿𠆲优𠋆储俪㑩傩傥俨凶兑儿兖内两册"
    "幂冻𪞝凛凯别删刭则刹刬刚剥剐剀创𠛅划剧刘刽刿剑㓥剂㔉劲𠡠动务胜劳势𪟝勚劢勋励劝匀匦汇匮区协却厍厌厉厣参叁丛咤吴呐吕呙员𠯟呗𪠳吣问哑启唡㖞唤丧乔单哟呛啬唝"
    "吗呜唢𠮶哔𪡏叹喽啯呕啧尝唛𪡃唠啸叽𪡞哓呒𪡀啴𠯠嘘㖊咝𪡋哒哝哕嗳哙喷吨咛吓哜噜𪠸呖𠰷咙亸喾严嘤𪢕啭嗫嚣𠱞冁呓啰嘱𪢠囱囵国围园圆图团𪢮垭𫭢𪣆执坚垩垴𪣒埚尧报"
    "场块茔垲埘涂坞尘𫭟堑𪣻垫坠𫮃堕𪢸坟垯垦坛𡒄垱埙压𡋤垒圹垆坏垄垅坜𪤚坝塆壮壶壸寿够梦伙夹奂奥奁夺奋姹妆姗𫰛娱娄𫝫妇娅𫝨娲妫㛀媪妈袅妪妩娴婳媭𫝬娆婵娇嫱嫒𪥰"
    "嬷𫝩嫔婴婶𪥿𫝮𫝭𪥫㛤娈𡠟孙学𡥧𪧀孪宫𪧘寝实宁审写宽宠宝将专寻对导尴届尸屃屉屡层屦𪨗属冈岘岛峡崃岗峥岽岚𡶴𫶇㟥嵝崭岖𡺃嵚崂𡺄峤峣峄峃崄嵘𫝵岭屿岳𪩎岿峦巅岩"
    "𪨷𪩘𢀖巯卺帅师帐带帧帏㡎帼帻𪩷帜币𪩸帮帱干几库厕厢厩厦庼厨厮𫷷庙厂庑废广𪪞廪庐厅弑弪张强𪪼𫸩弹弥弯彟彦彨后径从徕复征彻𪫌恒耻悦悮怅闷凄恶恼恽恻爱惬悫怆恺"
    "𢙏忾栗态愠惨惭恸惯怄怂虑悭庆㥪忧惫㤭怜凭愦慭惮𢙒愤悯怃宪忆𪫺𢙐𢙓恳应怿懔𢠁怼懑㤽㤖恹惩懒怀悬忏惧慑恋戆戋戗戬战戯戏户抛捝挟扪扫抡㧏挜挣𪭵挂采拣扬换挥搄损"
    "摇捣揾抢𢫬𪭢掴掼搂挚抠抟掺捞𪭾挦撑挠㧑挢掸拨𪮖抚扑揿挞挝捡拥掳择击挡㧟担据𪭧挤㧛𢬍拟摈拧搁掷扩撷摆擞撸㧰扰摅撵𪮶拢拦撄搀撺携摄攒挛摊搅揽敚败叙敌数敛毙𢽾"
    "敩斓斩断𣃁于时晋𬀪昼晕晖𬀩旸畅暂昵晔昙晓𪰶暧旷𣆐昽晒书会𦛨胧东栅𣐕栀𪱷枧𬂩条枭棁弃枨枣栋㭎栈栖梾桠㭏𣒌杨枫桢业极杩荣榅桤构枪杠梿椠椁𣏢椮桨椢椝桩乐枞楼标"
    "枢𣗊㭤样𣔌榝㭴桪朴树桦椫桡桥机椭横𣓿檩柽档桧槚检樯𣘴梼槟𪲛柠槛柜𪲎𬃊橹榈栉椟橼栎𪲮橱槠栌枥橥榇蘖栊榉樱栏𪳍权𣐤椤𪲔𪴙栾𣗋榄𣚚棂钦欧欤欢岁历归殁残殒𣨼殇㱮"
    "殚殓殡㱩歼杀壳毁殴𪵑毵毡氇气氢氩𣱝氲污决没况泄汹浃𬇙泾涚凉泪渌净沦渊涞浅涣减沨涡测浑凑𣲗浈涌汤沩准沟𪶄温浉涢湿沧灭涤荥沪滞渗卤浒浐滚满渔溇𬇹沤汉涟渍涨溆"
    "渐浆颍泼洁𣲘㴋潜𫞗润浔溃滗涠涩𣶩浇涝涧渑泽滪泶𬇕𫞚浍淀㳠浊浓㳡𣸣泞溁浕济涛㳔滥潍滨溅泺滤𪵱澛𣽷滢渎㲿泻浏濒泸沥潇潆潴泷濑潋澜沣滠𫞝洒𪷽滩𣺼灏漤㳕湾滦滟灾"
    "为乌烃无𪸩炼炜烟茕焕烦炀㶽𪸕煴𤈶𤇄荧𤆡炝𤇹𤋏𬉼热颎炽𬊤烨灯炖烧𬊈烫焖营灿烛烩㶶熏烬焘𫞡𤇃𦶟烁炉𤇭烂𪹳𫞠争爷尔墙牍牵荦牦𪺭犊牺状狭狈𪺽狰犹狲犸狱狮𪺷奖独𤞃"
    "狯猃狝狞㺍获猎犷兽獭献猕猡𤞤𫞥现珐珲玮玚琐瑶莹玛玱𪻲𪻐琏𫞩𬍤𬍡𪻺琎玑瑷珰㻅环玙瑸𫞨玺𫞦𪻨𬍛琼珑璎𤦀瓒𤩽瓯瓮产亩毕画异当𪽈畴叠痉𪽪痳痹疴痖疯疡痪瘗疮疟瘆𪽷"
    "疭瘘疗痨痫瘅𤶊疠瘪痒疖疬癞癣瘿瘾痈瘫癫发皑𤾀疱皲皱盗盏尽监盘卢𪾔𪾣眦众𪾢睁睐睾眍䁖瞒𥆧瞆睑𪾸𪾦眬瞩矫硅硁硖砗砚𥐻硕砀砜确码䂵硙砖硵碜碛矶硗䃅硚硷础𬒈𥐟碍"
    "矿砺砾矾𪿫砻禄祸祯祎祃禅礼祢祷秃籼税秆䅉棱禀种称䅟稣积颖秾穑秽稳穞窝洼穷窑窎窭窥窜窍窦窃𥩟𫁟竞笔笋笕䇲笺筝节范筑箧筼𥬠筿𬕂笃筛筚𥮾箦𫂆篓箪简𫂃篑箫檐筜帘"
    "篮𥫣𥬞筹䉤箓篯箨籁笼签笾簖篱箩吁粤糁粪粮粝籴粜纟𫄙纠纪纣𬘓约红纡纥纨纫纹纳纽纾纯纰纼纱纮纸级纷纭纴𬘘𫄛纺䌷细绂绁绅纻绍绀绋绐绌𫄟终组䌹绊𫟃绗结绝𫄠绦绔绞"
    "络绚𫄢给𫄡绒𬘡绖统丝绛绢𫄨𦈌绑绡𬘫绠𦈋绨𫟄绤𬘩绥䌼经𫄧综𬘭缍𫄫绿𫟅绸绻𬘯𬘬绶维绹绾纲网缀纶绺绮绽绰绫绵绲缁紧绯𦈏绪绬缃缄缂线缉缎𫟆缔缗缘𫄬缌编缓缅𫄭纬𦈕"
    "缑缈练缏𦈉𦈑缇萦缙缢缒𫄰𦈔绉缣缊缞缚缜缟缛县缝𦈚缡缩𬙂𫄳纵缧䌸缦絷缕𫄲缥𦈐总绩𫄴绷缫缪𫄶𦈝𰬸缯𦈛织缮缭绕𦈎绣缋𫄤绳绘𫄱茧缳缲缴𫄷𫄣䍁绎𦈡继缤缱䍀𫄸𬙊颣缬"
    "纩续缠缨𬙋纤𫄹缵𫄥缆钵䓨罂罚骂罢罗罴羁芈羟羡义𫅗膻习翚翘翙耧耢圣闻联聪声耸聩聂职聍𫆏听聋肃胁脉胫𣍰脱胀肾胨脶脑𣍯肿脚肠腽腘肤䏝胶𦝼腻𪱥胆脍脓脸脐膑𣎑腊胪"
    "脔臜卧临台与兴举旧舱𫇛舣舰舻艰刍兹荆庄茎荚苋𰰨华苌莱万荝莴叶荭𫈎荮苇荤𫇭莳蒀莅𫇴苍荪盖𦰏莲苁莼荜𬜬蒌蒋葱茑荫𫈟荨蒇荞荬莸荛𫈵蒉荡芜萧𫈉蓣𫇽蕰𫉁荟蓟芗蔷荙"
    "莶荐萨䓕苧䓓荠蓝荩艺药薮䓖苈𫉄蔼蔺萚蕲芦苏蕴苹藓蔹𦻕茏兰蓠萝蔂𬟁处虚虏号亏虬蛱蜕蚬𬟽蚀猬虾虱蜗蛳蚂萤䗖蝼螀𫋇蛰蝈螨𫋌𫊸虮蝉蛲虫𫊻蛏蚁𧏗蚃蝇虿蝎蛴蝾蚝𧏖蜡"
    "蛎𫊮蟏蛊蚕蛮𧑏术卫冲衮补装里裈袆裤裢褛亵𫌀裥袯𫋹袄𫋷𫋻裣裆褴袜衬𧝝袭襕𫌇见觃规觅视觇𫌪觋觍觎亲觊觏觐觑𫌭觉𫌨览觌观觞觯触讠订讣计讯讧讨𬣙讦𫍙讱训讪讫托记"
    "讹𫍛讶𫍚讼䜣诀讷𫟞讻访设许诉诃诊𧮪诂诋𫟟讵诈𫍡诒𫍜诏评诐诇诎诅𬣞词咏诩询诣试诗𬣳诧诟诡诠诘话该详诜𫍣诙诖𫍥诔诛诓夸𫍪认诳诶诞诱诮语诚诫诬误诰诵诲说𫍨谁课"
    "𫍮𫟡谇𫍬诽𫍧谊訚调谄谆谈诿请诤诹诼谅𬣡论谂谀谍谞谝𬤊谥诨𫍩谔𫍳谛谐谏谕咨𫍱𫍰讳𬤇谙𫍯谌讽诸谚谖诺谋谒谓誊诌𫍸𫍷谎谜𫍲谧谑谡谤谦讲谢谣谟谪谬𫍹𫍴讴𫍵谨谩哗"
    "𫟠𰶎𫍻证𫍢谲讥𫍤𬤝谮识谯谭谱𫍽𫍦谵译议谴护诪䛓誉谫读谉变詟䜩雠谗让谰谶谠谳岂竖丰艳猪𫎆豮猫𫎌䝙贝贞贠负财贡贫货贩贪贯责贮贳赀贰贵贬买贷贶费贴贻贸贺贲赂赁"
    "贿赅资贾贼赈赊宾赇赒赉赐𫎩赏𧹖赔赓贤卖贱赋赕质赌䞐赖赗赚赙购赛赜𧹗贽赘赟赠𫎫赞赡赢赆𫎬赃赑赎赝𫎦赣赪赶赵趋趱迹践踊跄𫏐跸跖蹒踪𫏆跷𫏋跶趸踌跻跃䟢踯跞踬蹰"
    "𨀁跹𨅬蹑蹿躜躏躯𨉗车轧轨军𫐄轪轩轫𫐅𨐅轭𫐇𬨂软轷𫐉轸𫐊轱𫐈轴轵轺轲轶轼𫐌较𨐈辂辁辀载轾𪨶辄辅轻𫐏𫐐辆辎辉辋辍𫐎辊辇𫐑辈轮辌𫐓辑辏𬨎𫐒输辐辗舆辒毂辖辕辘𫐖"
    "转𫐕辙轿𫐗辚𫐘轰𫐙辔轹𫐆轳办辞辫辩农迳这连进游运过达违遥逊递远适𫐷迟迁选遗辽迈还迩边逻逦郏邮郓乡邹邬郧𫑘邓𬩽郑邻郸𫑡邺郐邝酂郦腌丑酝蒏医酱酰酦𬪩𫑷酿衅酾"
    "酽释厘钅钆钇钌钊钉钋𫟲针𫓥钓钐钏𫓦钒𫟳𨰿𬬩钗钍钕钎䥺𬬱钯钘钭𫓪𫓧钠𨱂钝钤钣钑钞钮𫟴𫟵𫓨钧𨱁钙钬钛钪铌𨱄铈𨱃钶铃钴钹铍钰钚铀钿钾𨱅铊铉𬬿铇铋铂𫓬钷钳铆铅𫟷"
    "钺𫓭钩𬬸钲𬭁鿭钼钽𬬹锎锫铏𫟹铰铒铬𫟸𫓴铪银𫓲𫟻铳铜𫓯𫓰铚𫟶铣铨铢铭铫铦衔铑铷铱铟铵铥铕铯铐铞锐𨱇销锑锉铝镅锒锌钡𨱈铤铗𬭎锋𫓶铻锊锓𫓵铘锄锃锔锇铓铺铖锆锂"
    "铽锍锯𬬮钢𬬭锞𨱋录锖锩铔锥锕锟锤锱铮锛𫓻𫓽𬭚锬锭锜钱𫓹𫓾锦锚锠锡锢错锰铼镎𫓸锨锪𨱉钫钔锴锳𫔂锅镀𫔄锷铡钖锻锽锸锲锘锹𬭤𨱎锾键锶锗钟镁𫟿镑𫔅𬭩镕锁镉𫔈镈锝"
    "𫔇镃钨蓥镏铠铩锼镐镇𨱍镒镍镓鿔𨰾镞𨱌链𨱒镆镙𬭬镠镝铿锵𬭭镗镘镛铲镜镖镂𫔊𫓩錾镚铧镤镪䥽𬭸锈𫔌铙𨱑𫔍𫓱铴𫔎𨱓𨱔镣铹镦镡镫镨䦅锏镄𬭼𫓺镌镰䦃镯镭铁镮铎铛𫔁𫟼"
    "镱锿铸𫠁镬镔鉴镲锧镴铄镳镥𬬻镧钥镵镶𫔔镊镩锣钻銮凿镢镋长门闩闪闫闬闭开闶𨸂闳闰𨸃闲间闵𫔯闸𫠂𫔰阂阁阀闺闽阃阆闾阅𫔴阊阉阎阏阍阈阌阒闱𬮱阔阕阑阇阗𫔶阘闿阖"
    "阙闯关阚阓阐辟阛闼陉陕阵阴陈陆阳陧队阶𬮿陨际𬯎随险𬯀陦隐陇隶隽虽双雏杂鸡离难云电霡𫕥雾𪵣霁雳霭叇灵叆靓静靔腼𫖃靥鼗巩绱鞒𫖇缰鞑鞯韦韧韨韩韪𫠅𫖔韬鞲韫𫖒韵"
    "响页顶顷项顺顸须顼颂𫠆颀颃预顽颁顿𬱖颇领颌𬱟颉颐颏𫖯头颒颊颋颕𫖳颔颈颓频𩓋𩖖𫖶颗题额颚颜颙颛𫖮愿颡颠类颟𫖹颢顾颤颥显颦颅颞颧风飐飑飒𩙥飓𩙪飔飏飖飕𩙫飗飘"
    "飙飚𫗋飞饣饥饤饦𫗞饨饪饫饬饭饮饴𫗢𫗣饲饱饰饳饺饸饼糍饷养饵饹饻饽馁饿𫗦馂饾𫗧余肴馄馃饯馅𫗠𫗪馆𫗬𫗥𫗮糇饧喂馉馇𩠌馎饩馏馊馌馍馒馐馑馓馈馔饶飨𫗴餍馋𫗵𫗩馕"
    "马驭冯𫘛驮驰驯驲𫘜驳𫘝𬳶𫘟𩧨驻驽驹𬳵驵驾骀驸𩧫驶驼𫘞驷骈𫘠𩧲𩧴𬳽𫘡骇骃骆𩧺骎𫘣𬳿骏骋骍𫘤𫘧骓𫘥𫘦骔骒骑骐𬴂𩨀骛骗𩨊𫘩𩨃𬴃𩨈𫘨骙䯄𩨄骞骘骝腾𫘬𫘫𫘪驺骚骟𫘭"
    "𫠋骡蓦骜骖骠骢驱骅𩧯骕骁𬴊骣𫘯骄验𫘰惊驿骤驴骧骥骦𫘱骊骉肮髅脏体髌髋𩭹𫘽鬓斗闹阋阄郁鬶魉魇鱼鱽𫚉鱾𩽹𫚌鲀鲁鲂𫚍鱿鲄𫠐𬶍鲅鲆𫚒𫚑𫚖𬶋鲌鲉鲏鲐鲍鲋鲊鲒鲘鲕𩽾"
    "𬶏𬶐䲟𫚓鲖鲔鲛鲑鲜𫚗𫚔鲓𫚛鲪𩾃鲝𫚚鲧鲠𩾁𫚙鲩鲤鲨鲬鲻鲯鲭鲞鲷鲴𫚡鲱鲵鲲鲳鲸鲮鲰𫚞鲶𩾇鲺𩽼鳀𬶟鲫𫚣鳊鳈鲗鳂䲠鲽鳇𬶠𫚢䲡鳅鲾𫚊鳆鳃𫚥鳒鳑鳋鲥𫚕鳏𫚤䲢鳎鳐𫚦鳍"
    "鳁鲢鳌鳓鳘𬶭鲦鲣鲹鳗鳛𫚧鳔𬶨鳉𫚋鳙𫠒𩾌鳕鳖𫚪鳟鳝鳜鳞鲟𬶮鲼鲎鲙𫚫鳣鳡鳢鲿鲚𫚈鳠𫚭鳄鲈鲡鸟凫鸠鸤凤鸣鸢𫛛𪉃𫛚䴓𫛜𫛞𫛝鸩鸨鸦𫛤鸰𫛡鸵𫁡鸳𪉈鸲鸮鸱鸪𫛣鸯鸭𫛦鸸"
    "鸹𪉆𫛩鸻䴕鸿𫛪鸽䴔鸺鸼𫛥𬷕鹀鹃鹆鹁𪉍鹈鹅𫛭鹄鹉𫛨𫛳鹌𫛱鹏鹐鹎鹊鹓鹍䴖鸫鹑鹒𫛵𫛶鹋鹙𫛸鹕鹗𬸘鹖鹛𫛷鹜䴗鸧𫛯莺𫛫𬸣鹟鹤鹠鹡鹘鹣鹚鹢鹞𫛽䴘鹝𫜀鹧𪉑鹥鸥鸷鹨𬸦𫜃"
    "𫛴鸶鹪𪉊𫜁鹔𬸪鹩鹫鹇𫜄鹬鹰鹭鸴𬸯㶉鹯䴙𫛢鹱鹲𬸚鸬𫛟鹴鹦鹳鹂鸾咸鹾碱盐丽麦𪎊麸𤿲𪎉𪎌𫜑么黄黉点党黪霉黡黩黾鼋鼌鼍鼹齐斋赍齑齿龀龁龂𬹼龅龇龃龆龄龈啮𫜪龊龉𫜭"
    "𬺈𫠜𫜬龋𫜮龌𬺓𫜰龙厐庞䶮𫜲龚龛龟𩨎𨱆䜤䲤鿒"
)
TRAD_TO_SIMP = dict(zip(_TRAD_CHARS, _SIMP_CHARS))
SIMP_TO_TRAD = dict(zip(_SIMP_CHARS, _TRAD_CHARS))
# 「台」在台灣正體裡是標準寫法（平台、台灣），不是簡體殘留；兩邊都允許。
SIMP_TO_TRAD.pop("台", None)


def _has_cjk(text: str) -> bool:
    return any("\u4e00" <= ch <= "\u9fff" for ch in text)


def _bilingual_strings() -> list[tuple[str, str, str]]:
    """把所有「簡中會用到」的字串收集起來：(來源標籤, zh-TW 值, zh-CN 值)。

    四種產生點都要掃，只掃字典物件會漏掉函式呼叫與三元分支
    （第 4、5 輪外部審查連續指出這裡的缺口：先是 `t3()`，再來是 `cnt()`）。

    第三類刻意**不依賴函式名**：只要是「連續三個字串常值、後兩個含中文」就當成
    (英文, 繁中, 簡中)。`t3()`／`L()`／`eqL()`／`cnt()` 以及以後新增的輔助函式
    都會被同一條規則覆蓋，不必再逐一補名單。
    """
    out: list[tuple[str, str, str]] = []
    for tw, cn in re.findall(r"'zh-TW'\s*:\s*'([^']*)'\s*,\s*'zh-CN'\s*:\s*'([^']*)'", HTML):
        out.append(("dictionary", tw, cn))
    for a, b, c in re.findall(r"'([^']*)'\s*,\s*'([^']*)'\s*,\s*'([^']*)'", HTML):
        if _has_cjk(b) and _has_cjk(c):
            out.append(("triple-literal", b, c))
    # 三元分支兩個方向都收（防禦性）：`x==='zh-TW' ? 繁 : 簡` 的 else 分支就是簡中值。
    # 第 7 輪之後正常情況這裡收不到東西，因為語言挑選一律走 t3()，
    # 由 test_language_is_only_selected_through_t3 守著。
    for m in re.finditer(
        r"(?:current|lang)\s*===\s*'(zh-TW|zh-CN)'\s*\?\s*'([^']*)'\s*:\s*'([^']*)'", HTML
    ):
        tag, first, second = m.groups()
        tw, cn = (first, second) if tag == "zh-TW" else (second, first)
        out.append((f"ternary {tag}", tw, cn))
    for v in re.findall(r"'zh-CN'\s*:\s*'([^']*)'", HTML):
        out.append(("zh-CN value", "", v))
    return out


def test_zh_cn_and_zh_tw_strings_use_the_right_script():
    """中文值不得混入另一種字形。

    實測案例（2026-12-21 第三輪外部審查）：`'UTC+08:00'` 的 zh-CN 寫成「台灣时间」，
    切到簡中就露「灣」。這類錯誤人眼掃不到（同一條的繁中欄是對的），所以用字表斷言：
    繁中值不得出現「只存在於簡體」的字，簡中值不得出現「只存在於繁體」的字。
    """
    items = _bilingual_strings()
    assert len(items) > 150, f"只收集到 {len(items)} 條雙語字串，字典或呼叫形式可能被改掉"
    bad = []
    for label, tw, cn in items:
        wrong_cn = sorted({ch for ch in cn if ch in TRAD_TO_SIMP})
        if wrong_cn:
            bad.append((label, "zh-CN", cn[:40], "".join(wrong_cn), "".join(TRAD_TO_SIMP[c] for c in wrong_cn)))
        wrong_tw = sorted({ch for ch in tw if ch in SIMP_TO_TRAD})
        if wrong_tw:
            bad.append((label, "zh-TW", tw[:40], "".join(wrong_tw), "".join(SIMP_TO_TRAD[c] for c in wrong_tw)))
    assert not bad, bad[:6]


LANG_HELPERS = (
    "function isEn(){return current==='en'}",
    "function pickLang(lang,en,zh){return lang==='en'?en:zh}",
    "function t3(en,zh,cn){return current==='zh-TW'?zh:(current==='zh-CN'?cn:en)}",
    "function eqL(en,zh,cn){return current==='zh-TW'?zh:(current==='zh-CN'?cn:en)}",
    "const L=(en,zh,cn)=>current==='zh-TW'?zh:(current==='zh-CN'?cn:en);",
)


def test_language_is_only_selected_through_the_helpers():
    """語言判斷只能出現在五個單行 helper 裡，呼叫端一律透過它們。

    這是被外部審查逼出來的結構：連續四輪各抓到一種新形狀（`t3()`、`cnt()`、
    三元分支、巢狀括號三元），再下一輪連 `current === 'en' ? …` 也逃掉了。
    補 regex 永遠追不完，於是把「挑語言」收斂成五個出入口：

    - `isEn()`：守衛（`if(isEn()) return`)
    - `pickLang(lang,en,zh)`：帶 lang 參數的格式器
    - `t3()` / `eqL()` / `L()`：依全域 `current` 挑字

    這條測試把五個 helper 的本體從原始碼移掉後，全檔不得再出現任何
    `current|lang === 'en'|'zh-TW'|'zh-CN'`。
    """
    body = script_body()
    stripped = body
    for sig in LANG_HELPERS:
        assert sig in stripped, f"找不到預期的語言 helper：{sig[:48]}"
        stripped = stripped.replace(sig, "")
    leftover = re.findall(r"(?:current|lang)\s*===\s*'(?:en|zh-TW|zh-CN)'", stripped)
    assert not leftover, f"helper 之外仍有 {len(leftover)} 處語言比較，請改用 t3()/isEn()/pickLang()"


def test_language_lookup_falls_back_to_english_not_the_other_chinese():
    """用字典索引取字時（`x[current]`、`phrases[base][lang]`），缺鍵必須退回英文原文。

    第 9 輪外部審查把「依 current/lang 取字典值」也算進同一家族。這種索引不是
    危險寫法（它沒有把同一句中文複製兩份），但前提是：缺 zh-CN 條目時要退回英文，
    而不是退回另一種中文——否則就會出現「簡中模式顯示繁中」那個原始症狀。
    """
    body = script_body()
    # localizeValue 的字典查找要有 hasOwnProperty 守衛
    assert "hasOwnProperty.call(hit,current)?hit[current]:null" in body, \
        "localizeValue 的字典查找沒有缺鍵退回英文的守衛"
    # 靜態文字節點那一輪也要有同樣守衛
    assert "Object.prototype.hasOwnProperty.call(phrases[base],lang)?phrases[base][lang]:base" in body, \
        "phrases 查找沒有缺鍵退回原文字的守衛"
    # 三語 helper 的預設分支必須是英文
    for sig in (
        "function t3(en,zh,cn){return current==='zh-TW'?zh:(current==='zh-CN'?cn:en)}",
        "function pickLang(lang,en,zh){return lang==='en'?en:zh}",
    ):
        assert sig in body, f"helper 的預設分支不是英文：{sig[:40]}"
