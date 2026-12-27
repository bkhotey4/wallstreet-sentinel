# Kronos 台美股影子預測

## 台美個股查詢

[個股模擬日 K](https://wallstreet-sentinel.pages.dev/kronos/stocks/?symbol=2330)與 Discord 的 `/kronos symbol:NVDA` 共用 `stocks/market.mjs` 和 `stocks/engine.mjs`。純數字先查上市再查上櫃，也能明確指定 `2330.TW` 或 `6488.TWO`。美股類別股可用 `BRK.B`。Discord 個股結果只有提問者可見。兩欄都不填仍顯示兩大指數。

- 只取 Yahoo Finance 已收盤的 40 根日 K，不傳持股或帳戶。台北 14 時、美東 17 時後才納入當日。用網站建置時的交易日曆檢查缺資料、重複、過期和異常價格。日曆不足會停算。
- 個股用 [Kronos-mini](https://huggingface.co/NeoQuasar/Kronos-mini) 和 [Kronos-Tokenizer-2k](https://huggingface.co/NeoQuasar/Kronos-Tokenizer-2k)。輸入開高低收，量額通道設為零。以股票代號和起始日期固定抽樣種子，T=1、top-p=0.9，抽 64 條路徑。逐日顯示四價中位數、收盤 P10–P90。若中位數不合 K 線關係，只標收盤點。這些分位數沒有做個股校準。
- 按查詢計算，不併入指數歷史分數、每日封存或任何正式模型、警報。首次網頁載入約 45 MB。Cloudflare 的 `/api/kronos` 只回單一公開代號的行情，GitHub Pages 也使用此端點。瀏覽器用 Web Worker 執行運算，可快取通過雜湊檢查的權重。
- Discord 主機使用 Node.js 22 和同一套 WebAssembly。從本目錄執行下列指令，模型和執行環境都留在忽略的資料目錄。只查指數無須額外安裝。

```powershell
.\.venv\Scripts\python.exe -X utf8 prepare.py --stocks
npm install --prefix ..\..\data_cache\kronos_lab\webengine --no-save --no-audit --no-fund --ignore-scripts onnxruntime-web@1.22.0
'{"input":"2330"}' | node stock_cli.mjs
```

`stocks/manifest.json` 記錄模型版本和檔案 SHA-256。庫內只放未內嵌權重的 ONNX 計算圖和 MIT 授權。升版時先以 `prepare.py` 取得固定版本原始碼，使用實驗環境和 onnx 1.17.0 執行 `export_stock.py` 重建，再核對編碼、解碼及端對端樣本。公開庫可用 `node tests_js/kronos.test.mjs` 離線測試行情與模型檢查。

## 台美指數定期實驗

以影子模式追蹤台股加權和標普 500 的短期預測。正式權重 0%，不修改個股評分或警報。Discord 以 `/kronos` 查詢，選填市場，不自動推播。[公開報告](https://bkhotey4.github.io/wallstreet-sentinel/kronos/)及[逐筆分數](published/scores.csv)每日隨新收盤更新。執行時將行情、官方程式、權重和結果寫入專案的 `data_cache/kronos_lab/`，無需讀取帳戶、持股或機器人憑證。模型和套件使用自己的 Python 3.10 環境，網站不需安裝 PyTorch。

## 開啟與重跑

在此目錄開啟 PowerShell。已經配置好的電腦，只需執行第一行更新行情、封存新預測和重算成績。第二行開啟報告。

```powershell
.\.venv\Scripts\python.exe -X utf8 daily.py
Invoke-Item ..\..\data_cache\kronos_lab\v1\report.html
```

可在台美市場各自收盤後執行 `daily.py`。休市或相同收盤日不重複推論。若錯過執行，只補足歷史行情，再對最新完整交易日建檔，略過的日子不補造逐日預測。本機排程於台北時間 07:30 和 16:30 執行 `daily.py --publish`，需電腦開機、排程運行及 GitHub 推送權限。普通的 `daily.py` 只更新本機。頁首列出最近封存時間，各市場另有起點、到期日與逾期提示。

第一次在新機配置時，先準備 Python 3.10、uv、Git 及專案的 `data_cache/econ_exchange_cal.json` 台股休市資料，然後在本目錄執行下列指令。首次下載須連網。後續推論讀本機權重。

```powershell
uv venv .venv --python 3.10
uv pip install --python .\.venv\Scripts\python.exe -r requirements.txt
.\.venv\Scripts\python.exe -X utf8 prepare.py
.\.venv\Scripts\python.exe -X utf8 daily.py
.\.venv\Scripts\python.exe -X utf8 lab.py backtest
.\.venv\Scripts\python.exe -X utf8 report.py
.\.venv\Scripts\python.exe -X utf8 -m unittest test_lab test_shadow
```

## 研究設計

- [官方程式](https://github.com/shiyu-coder/Kronos)及 [Kronos-small](https://huggingface.co/NeoQuasar/Kronos-small) 與 [Tokenizer-base](https://huggingface.co/NeoQuasar/Kronos-Tokenizer-base) 的版本與權重雜湊見 `prepare.py`。只用 CPU。若更換模型或試驗條件，使用另一個結果目錄，保留 v1。
- [台灣加權](https://finance.yahoo.com/quote/%5ETWII/history/) 與 [標普 500](https://finance.yahoo.com/quote/%5EGSPC/history/) 從 2016 年 12 月開始的每日開高低收，未調整，無成交量或成交額。當地 14 時與紐約 17 時為當日資料檢核起點。當前日線若過期、缺漏、價格矛盾或未收盤，停止新增。舊行情若與新資料重疊部分不符，先檢查來源與調整方式，避免覆寫。
- 台灣交易所年曆另扣除臨時颱風休市 [2026-07-10](https://www.cna.com.tw/news/afe/202607090360.aspx) 與 [2026-10-23](https://www.cna.com.tw/news/afe/202610220388.aspx)。美股使用 holidays 的 NYSE 日曆。如遇新臨時休市或年曆資料不足，檢查 `v1/runs.log` 與報告，先核對交易所公告。舊預測的日期若與實際交易日不符，該筆會另列警示，暫不計分。
- 每次以 40 根日 K 產生 64 條獨立抽樣路徑。固定種子規則、T=1 與 top_p=0.9。每批 64 個輸入各抽一次以保留原始分布。看第 5、12 交易日的收盤報酬及此前任一日收盤相對起點下跌至少 5% 的事件。圖中 10 至 90 百分位的抽樣帶可能嚴重偏窄。
- 回測從 2024-07 第一個交易日起，每隔 12 個交易日取一個起點。僅用當時及以前的價格，未來日期從實際報價索引取得，可能包含事後才知道的休市。2026-01-01 起算為保留期。這次未依結果調參，未獨立確認所選權重的預訓練截止日。
- 「全部歷史」取此前已有 20 日波動、且其後 12 日也已走完的所有歷史路徑。「相近波動」選出 20 日日對數報酬標準差最接近起點的 252 條。比較中位數誤差、實際覆蓋、區間寬度、80% 區間分數及 Brier。「收盤不變」只比較中位數誤差。
- 每個 `v1/daily/市場/日期.json` 保存輸入、模型版本、建立時間、種子、未來日期、路徑與基準分位數。回測另放 `v1/backtest/`。兩者分開計分。`v1/scores.csv` 的報酬與事件機率是小數，誤差與寬度是百分點，覆蓋為 0 或 100。逐日預測會重疊，不可當成獨立樣本。

## 發布範圍

執行 `report.py --export` 可在 `published/` 產生公開報告、計分 CSV 和 `shadow.json` 摘要。指數查詢時網站與 Discord 只讀通過欄位檢查的摘要，無須匯入模型。Discord 會選用本機或隨程式附帶的較新資料，網站建置期間可能有短暫時間差。正式預測中心另列既有 3、12 個月情境，不會把短期模型混入正式計算。

`daily.py --publish` 使用隔離的暫存目錄和 Git 工作區，僅在收盤起點改變時推送三份公開檔案到公開倉庫 `main`，由既有網站工作流程部署。任一市場失敗、日期倒退、舊預測變動或計分列缺漏就停止發布。若碰上其他推送，保留遠端版本並在下一次重試。原始 K 線檔、模型權重、本機日誌和個別模擬路徑皆保留在本機。

模擬日 K 分別採用 64 條路徑的開高低收中位數。高低價不合理時該根留空。最早只有收盤路徑的紀錄，以相同輸入和種子重現，逐點核對所有收盤路徑完全一致後才另存繪圖資料，原紀錄不變。

首輪回測共 102 個起點。2026 年保留期的四組平均誤差皆高於收盤不變，抽樣區間涵蓋實際值的比例只有 5.3% 至 35.0%。樣本小，需持續追蹤當時真正封存的預測。是否採用將取決於後續獨立紀錄能否穩定改善對應期限的基準與區間校準。
