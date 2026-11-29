## 週報簡報（每週日班最後一步；2026-11-29 使用者同意）

網站的 /deck 是給使用者的朋友看的「一週重點簡報」。圖、數字、時間軸上的漲跌、展望頁的機率都由網站每次建置自動重算；**你只寫 research_feed/deck.json 的文字**。上一份就是格式範本：先 Read research_feed/deck.json，照同樣的欄位寫這一週。

使用者對第一版的回饋（一定要做到）：「不是只有表現數據起伏，那我請工讀生看數據就好了」——要的是**原因、華爾街的看法、產業動向、往後看**，不是複述漲跌。

### 先檢查要不要寫
先 Read research_feed/deck.json：如果 week 已經是這一週（週一到週日），而且 updated 在 12 小時以內，代表這週已經寫好了，**不要重寫**，回報「週報簡報已是本週版本，略過」即可。如果週報之後發生了足以改變主線的大事（例如重大事件、央行意外），可以只改受影響的那幾張，updated 改成現在。

### 欄位
- week：這一週，格式「YYYY-MM-DD～MM-DD」（週一到週日）。updated：「YYYY-MM-DD HH:MM 台北」（先看時鐘）。edition：「週報」。
- title：一句話，四件事以內。one：這週的主線，兩三句，講力量怎麼拉扯，不是列漲跌。
- cover_chart 固定 "week"；nuclear_step 只有核電題目時才放。
- misses：本站這週判斷錯的地方，一兩句（讀 forecast.json、tw_forecast.json 已到期的題目）。沒有就寫空字串。
- days：週一到週六每天一件大事（{"d": "YYYY-MM-DD", "t": "…"}），寫人做了什麼、公布了什麼；漲跌數字網站會自己補，不要寫。
- slides：5～7 張，每張回答一個朋友會問的問題（title 用問句）：
  - one：答案的第一句。
  - chart：可用的圖（網站自動畫）："nvda"（輝達對費半）、"yield"（美國 10 年期殖利率）、"tw_days"（台股每日）、"foreign_months"（外資每月買賣超）、"margin"（融資維持率對追繳線）、"sectors"（美股各產業本週漲跌）、"nuclear"（核電流程）、"week"；可以是清單。沒有合適的就不放。
  - points：發生了什麼，2～4 條，事實＋日期＋來源。
  - views：華爾街（或台灣投顧）怎麼說，每條 {"side": "看多|看空|中立", "who": "機構＋人名", "view": "一句", "why": "他的理由", "src": {"name", "url"}}。**只能用你讀過內文的文章**（CNBC、Reuters、WSJ／Bloomberg 轉載、Yahoo Finance、中央社等），網址要是那篇文章本身；讀不到內文就不要放。評等寫「調升評等／看好／中立」，**不要寫「買進」「賣出」「目標價」**。
  - tw：對台灣代表什麼（供應鏈、新台幣、外資、族群）。
  - ahead：往後看：接下來要看什麼訊號、各種結果代表什麼；不要預測價格。
  - src：這張的主要來源。網站卡片用 "card:卡片標題關鍵字"（例：card:台股進場環境、card:每日深度研判、card:政府穩市場、card:產業體檢）。
- 產業張：kicker「問題 N」、chart "sectors"、industries 清單：{"name", "why", "tw", "syms": [["代號", "中文名"]], "src"}，3～5 個這週真的有消息的產業；syms 用網站有的代號（美股代號、台股 2330.TW、港股 0981.HK）。
- 一定要有「多空對照」張（views 把這週讀到的看多、看空理由並列）和「下週要看什麼」張（points 每條：時間＋事件＋為什麼重要）。展望頁、即時數字、行事曆網站會自己加，不用寫。

### 規則
- 只有讀過內文的新聞才能當原因；找不到就直說。數字要和網站或官方原文一致（本站 /macro_dash.json、/upcoming.json、research_feed 各檔）。
- 不寫個人化的進出場價格、時點或「買進、賣出、目標價、低估、高估、加碼參考區、進場參考區」。
- 不放任何持股或個人資料。
- 寫完用 python3 -c "import json;json.load(open('research_feed/deck.json',encoding='utf-8'))" 確認 JSON 正確，再和口播一起 commit、push（commit 訊息寫「週報簡報 YYYY-MM-DD～MM-DD」）。
