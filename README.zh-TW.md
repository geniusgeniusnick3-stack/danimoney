# Danimoney（戴尼瑪尼）— 放貸作業平台（展示版）

> [English version →](README.md)
>
> **Live demo →** [geniusgeniusnick3-stack.github.io/danimoney](https://geniusgeniusnick3-stack.github.io/danimoney/)

一套**非託管**放貸 SaaS 的架構與程式碼展示：客戶綁定受限制的交易所 API
key，平台代為在 P2P funding 市場放貸。**資金始終留在客戶自己的交易所帳戶**。

> **本 repository 是脫敏展示套件。** 裡面所有數字都是合成的，不代表任何真實
> 帳戶，也不代表真實績效。**這個展示包不會連接任何交易所**，沒有即時帳戶，
> 也沒有任何真實下單路徑。

## 可以看什麼

| 路徑 | 內容 |
|---|---|
| **[Live demo](https://geniusgeniusnick3-stack.github.io/danimoney/)** | 儀表板直接在瀏覽器跑，合成資料，不用安裝 |
| [`ARCHITECTURE.md`](ARCHITECTURE.md) | 系統設計、安全模型、每個決策背後的理由（英文） |
| [`strategy_interface.py`](strategy_interface.py) | **可直接執行**。決策流程：市場快照 → 政策 → 風控閘門 → 下單計畫 → 可重放的決策紀錄 |
| [`app/`](app/) | UI 程式碼節錄：版面骨架、儀表板 i18n 字典、登入流程、設計系統 |
| [`index.html`](index.html) | 儀表板本體，跑在合成資料上（介面英文，可切換繁中／簡中） |
| [`PRODUCT.md`](PRODUCT.md) | 產品範圍與安全限制 |

策略介面只要標準函式庫就能跑：

```bash
python3 strategy_interface.py
```

它會印出四種市場情境（正常、錢包幾乎借滿、市場利率低於地板、無餘額）與冷卻
機制示範，最後給一份重放摘要。**每一筆決策都會記錄「為什麼」——包含那些決定
什麼都不做的。**

## 架構一句話

```
網站（Next.js）→ workers（Node）→ 放貸引擎（Python，每租戶一個行程）→ 交易所
```

三個設計支點：

1. **資金留在客戶帳戶。** 從不申請提款權限，所以平台**無法**把錢轉出去 ——
   這由交易所的權限模型強制，不是靠承諾。
2. **政策是注入的，不是寫死在邏輯裡。** 策略接收一個政策物件；本 repo 附的是
   `ExamplePolicy`，每個值都是明顯的佔位值。生產版從私有設定檔建構同一個物件
   —— 這是架構可以公開、數字可以保留的原因，也是決策能被重放的原因。
   （設定檔載入器不在這個 bundle 裡。）
3. **風控閘門 fail-closed。** 檢查無法評估時，答案是「不」。會 fail-open 的
   閘門看起來像保護，實際上沒有。

其餘細節（包含還沒做好的部分）寫在 [`ARCHITECTURE.md`](ARCHITECTURE.md)。

## 資料與安全邊界

這個展示版刻意**不包含**：

- 交易所 API 憑證、金鑰綁定加密、已驗證 client
- 下單、撤單、對帳或任何寫入路徑
- 生產政策數值：利率地板、曝險上限、拆單規模、期限規則、資金配置規則
- 客戶資料、真實餘額、真實鏈上地址、租戶識別碼
- 基礎設施細節：主機、路徑、埠號、部署設定
- 真實績效宣稱

所有歷史資料使用合成 ID，例如 `DEMO-000001`、`DEMO-EARN-000001`。

## 本機啟動儀表板

```bash
python3 -m http.server 8766 --bind 127.0.0.1
```

然後開啟 `http://127.0.0.1:8766/index.html`。

## 測試

決策流程附測試，因為上面那些宣稱都是可以被機械檢查的：

```bash
python3 -m pytest -q      # pytest 是唯一的開發相依
```

36 個測試涵蓋：每個分支（place / hold / veto）、fail-closed 路徑（無法讀取的
值、入口與風控閘門兩處的 `NaN`/`inf`）、下單規模與拆單、重放摘要，以及這個
repo 宣稱的邊界：只用標準函式庫、沒有網路或交易所 client、不含生產政策數值。

## 技術棧

| 層 | 技術 |
|---|---|
| 網站 | Next.js（App Router）、React、TypeScript |
| 資料 | PostgreSQL、Drizzle ORM |
| Workers | Node.js（TypeScript），每租戶一個 supervisor |
| 放貸引擎 | Python 3.11+，標準函式庫 + 交易所 REST |
| 儀表板 | 單檔 HTML/CSS/JS，吃合成 JSON |

## 關於 `app/`

`app/` 是**程式碼節錄，不是可直接執行的應用程式**。它只收錄承載設計決策的檔案：
版面骨架、i18n 字典、登入頁與設計系統。資料層、認證後端、API 路由與測試都沒有
包含在內，所以在這裡 `next build` 不會成功。請把它當閱讀材料。

## Repository 結構

```text
ARCHITECTURE.md               系統設計與工程決策（英文）
strategy_interface.py         可執行的決策流程示範
tests/                        決策流程的 pytest 測試
PRODUCT.md                    產品範圍與安全限制
index.html                    放貸作業儀表板
app/                          UI 程式碼節錄（Next.js）
data/                         合成示範資料
README.md                     English version
```

## 已知限制

誠實的架構文件要列出還沒做好的部分：

- **只支援單一交易所。** 跨交易所比價會改變下單規模的計算方式，不只是換 client。
- **曝險上限是靜態的。** 動態上限（依波動或使用率調整）已設計但未實作。
- **入金歸屬靠地址。** 客戶若從每次產生新地址的合約帳戶轉入，對應關係會斷，
  需要人工處理。
- **儀表板刻意唯讀。** 因此操作類動作需要另一條已驗證的路徑 —— 比較麻煩，
  但這是刻意的。
