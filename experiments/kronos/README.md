# 台美指數 Kronos 實驗

這是與正式預測、網站警報及 Discord 通知分開的獨立研究。[公開報告](https://bkhotey4.github.io/wallstreet-sentinel/kronos/)及[逐筆分數](published/scores.csv)為審核後的快照。執行時將行情、官方程式、權重和結果寫入專案的 `data_cache/kronos_lab/`，無需讀取帳戶、持股或機器人憑證。模型和套件使用自己的 Python 3.10 環境，網站不需安裝 PyTorch。

## 開啟與重跑

在此目錄開啟 PowerShell。已經配置好的電腦，只需執行第一行更新行情、封存新預測和重算成績。第二行開啟報告。

```powershell
.\.venv\Scripts\python.exe -X utf8 daily.py
Invoke-Item ..\..\data_cache\kronos_lab\v1\report.html
```

可在台美市場各自收盤後執行 `daily.py`。休市或相同收盤日不重複推論。若錯過執行，只補足歷史行情，再對最新完整交易日建檔，略過的日子不補造逐日預測。每日任務只更新本機，公開報告的更新時間另列於頁首。

第一次在新機配置時，先準備 Python 3.10、uv、Git 及專案的 `data_cache/econ_exchange_cal.json` 台股休市資料，然後在本目錄執行下列指令。首次下載須連網。後續推論讀本機權重。

```powershell
uv venv .venv --python 3.10
uv pip install --python .\.venv\Scripts\python.exe -r requirements.txt
.\.venv\Scripts\python.exe -X utf8 prepare.py
.\.venv\Scripts\python.exe -X utf8 daily.py
.\.venv\Scripts\python.exe -X utf8 lab.py backtest
.\.venv\Scripts\python.exe -X utf8 report.py
.\.venv\Scripts\python.exe -X utf8 test_lab.py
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

另行執行 `.\.venv\Scripts\python.exe -X utf8 report.py --export` 時，只在 `published/` 產生公開報告和計分 CSV，供檢查後發布。輸出不包含原始 K 線檔、模型權重、本機執行紀錄或個別模擬路徑。網站只複製這兩個靜態檔，不會呼叫模型或改動正式權重。

首輪回測共 102 個起點。2026 年保留期的四組平均誤差皆高於收盤不變，抽樣區間涵蓋實際值的比例只有 5.3% 至 35.0%。樣本小，需持續追蹤當時真正封存的預測。是否採用將取決於後續獨立紀錄能否穩定改善對應期限的基準與區間校準。
