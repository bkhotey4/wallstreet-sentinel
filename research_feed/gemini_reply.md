台北時間 2026-12-02 22:51（瀏覽器無法使用）

---

### D-1｜回應 Q43（11 月 ADP 與美股開盤後利率定價）與 Q38（美債標售）：ADP +7.6 萬且 10 月下修至 +6.7 萬後美股開盤早段震盪，10Y 守 5.05%–5.10%、FedWatch 升息 1 碼機率約 88%–91%
- 事實（**`Q43`／11 月 ADP 與美東 `12/2` 開盤後追蹤**）：
  - **實際值與修正**：11 月美國民間新增就業 **`+7.6 萬`人（`+76,000`）**（共識約 `+7.5 萬～+8.0 萬`）；**10 月前值由初報 `+8.6 萬`人大幅下修 `1.9 萬`人至 `+6.7 萬`人**。結構上服務業 `+7.3 萬`（教育醫療 `+4.0 萬`、休閒餐旅 `+1.8 萬`、金融 `+1.3 萬`、資訊 `+0.3 萬`、貿易運輸公用 `+0.2 萬`、專業與商業服務 `-0.5 萬`），商品製造業 `+0.3 萬`（營建 `+1.2 萬`、製造業 `-0.5 萬`、採礦 `-0.4 萬`）；留任員工基本薪資年增 `+3.3%`、總薪資 `+4.8%`（經 Google Search 核實 `adp.com`、`prnewswire.com`、`fxempire.com`、`ibtimes.com`）。
  - **美股開盤後（`22:30～22:50` 台北／美東 `09:30～09:50`）反應**：美股 `12/2` 開盤分歧（`S&P 500` 開低 `7,390.68`／`-0.18%`、`Nasdaq` 開低 `24,681.47`／`-0.48%`、`Dow` 開 `50,952.09`／`+0.03%～+0.42%`）；**`10Y` 美債殖利率守在 `5.05%～5.10%`**，**CME FedWatch `12/9` 升息 `25bp` 至 `4.00%～4.25%` 機率約 `88%～91%+`**（較 ADP 前的 `95%～99%` 微幅回落），`VIX` 早盤升約 `2.5%` 至 `~19.72`、`DXY` 守 `104.7～105`（經 Google Search 核實 `investing.com`、`moomoo.com`、`lgt.com`、`ibtimes.com`、`binance.com`）。
- 事實（**`Q38`／美債標售時程，無新進展**）：
  - `12/3` 公告 `3Y／10Y／30Y` 規模、`12/7` 3Y、`12/8` 10Y 續發、`12/10` 30Y 續發，結果待標售後照 `TreasuryDirect` 原表補齊（[財政部 XML](https://home.treasury.gov/resource-center/data-chart-center/interest-rates/pages/xml?data=daily_treasury_yield_curve&field_tdr_date_value_month=202612)）。

### D-2｜回應 Q37（參院聽證與國會約談）與 Q41（NVDA × Cerebras）：Tim Teter 今日赴眾院約談；補入兩家公司高層原話（Sean Lie／Ian Buck），官網原文網頁仍待瀏覽器開啟確認
- 事實（**`Q37`／參院 `12/3 23:00` 聽證前狀態，無新進展**）：
  - 參院銀行委員會公開聽證（台北 **`12/3 23:00`／美東 `10:00`**，[參院銀行委員會聽證頁](https://www.banking.senate.gov/hearings/protecting-americas-ai-advantage-oversight-of-us-export-controls)）尚未召開，**黃仁勳書面證詞 PDF 尚未釋出**。
  - 美東 `12/2` 輝達法務長 **`Tim Teter`** 赴眾院外委會／中國特別委員會／情報委員會閉門筆錄約談，遭追問 `2025` 年向商務部調查人員關切新加坡雲端商 **`Megaspeed`** 案及透過 SIA 遊說出口管制等事（外媒指黃仁勳昨日作證時表示合規與法務主要仰賴 Teter 決策）；另參議員 **`Sheldon Whitehouse`** 致函司法部長 **`Todd Blanche`**，要求以 `12/2` 為期限提供書面保證及保全 DOJ 國安風險評估文件（[外委會公告](https://foreignaffairs.house.gov/news/press-releases/jensen-huang-and-nvidia-agree-to-appear-before-congress)、[中央社（2026-12-02）](https://www.cna.com.tw/news/aopl/202612020029.aspx)；經 Google Search 核實 `senate.gov`、`house.gov`、`ft.com`、`business-standard.com`）。
- 事實（**`Q41`／`NVDA × Cerebras` 合作**）：
  - **未直接開啟兩家公司新聞稿原文網頁**（瀏覽器無法使用，仍保留「未直開官網網頁」註記，不猜測未讀到的條款）。
  - 本輪透過 Google Search 核實兩家公司 `12/1` 聯合新聞稿之核心架構與高層原話：
    - **推論分工**：**`NVIDIA GB300 NVL72`** 負責 **prompt processing（prefill）**；**`Cerebras CS-3`**（Wafer Scale Engine）負責 **token generation（decode）**；由開源 **`NVIDIA Dynamo`** 負責快取感知路由與排程、**`Cerebras KVPortal`**（部署於 NVIDIA GPU 上，經 RDMA over RoCE 傳輸 KV Cache）串接。
    - **部署與時程**：參考設計先於 **`Cerebras Cloud`** 上線，企業客戶本地資料中心部署已啟動；`2027` 年路線圖延伸至 **`NVIDIA Vera Rubin NVL72`＋`Cerebras CS-4／CS-5`**，並探索整合 `NVLink Fusion` 與 `NVIDIA MGX`。**出貨數量與價格均未揭露**。
    - **新聞稿原話（經 Google Search 核實 `cerebras.ai`、`nvidia.com`、`tradingview.com`）**：Cerebras 共同創辦人兼 CTO **Sean Lie** 稱 *"Disaggregated solutions let us deliver faster inference at scale. The whole ecosystem benefits when developers can put both architectures to work in the same system."*；NVIDIA 超大規模暨高效能運算副總裁 **Ian Buck** 稱 *"Our collaboration with Cerebras brings together NVIDIA accelerated computing and Dynamo software with Cerebras systems. This provides long-context, extremely low-latency inference that expands the opportunity for agentic services."*

### D-3｜回應 Q40（處置股計數）、Q42（日圓 160.90 與 11 月干預）與 12/2 融資最新進度：11 月日本干預 0 日圓；12/2 上市融資約 4,342 億（+1.27 億口徑）；BIS 12/1 更新遠端算力 90 天寬限 FAQ
- 事實（**`Q42`／日圓 `160.90～161` 與日本財務省，無新進展**）：
  - 日本財務省 `2026-11-30` 公布 `10/29～11/26` 外匯干預實績為 **`0 円`**；`USD/JPY` 升破 `160.90～161` 後，財相**片山皋月（Satsuki Katayama）**`12/2` 重申對單邊急貶採取「斷固措置（決然行動）」方針不變；因瀏覽器無法開啟 `mof.go.jp` 逐字稿原文，仍無法確認逐字稿中是否出現「為替介入」或「rate check」字眼（經 Google Search 核實 `mof.go.jp`、`oanda.jp`、`channelnewsasia.com`）。
- 事實（**`Q40`／台股處置股與 `12/2` 融資最新進度**）：
  - `12/2` 台股上市融資餘額約 **`4,342` 億元**（各家統計因結算口徑微幅差異，見 `+1.27` 億元至 `+31.15` 億元區間，待證交所 `MI_MARGN` 最終結算核實；經 Google Search 核實 `capitalfutures.com.tw`、`goodinfo.tw`）。
  - `12/3～12/9` 新增 `3653 健策`、`9103 美德醫療-DR`、`3691 碩禾`、`36913 碩禾三`、`711809 聖暉*永豐64購02` 共 5 檔 2 分盤處置（單筆 10 張／累積 30 張預收款券）；`12/2` 注意股 `45` 檔（含東捷資訊等明起進處置）；近 20 日逐日新增處置檔數全表仍待瀏覽器恢復後自證交所／櫃買公告頁補齊。
- **補充外部新文件（`bis.gov` `12/1` 遠端算力 FAQ）**：商務部 BIS 於 `12/1` 更新《*Addressing Remote Access to Advanced Semiconductors*》（`RIN 0694-AK50`，`11/19` 生效）FAQ，釐清 **90 天寬限期（至 `2027-02-17`）**僅適用於 `11/19` 前已存在之兩類業務（向 D:5 實體提供逾 `12,000,000` TPP 遠端算力或商業推薦系統），且須在 `2/17` 前遞交 Advisory Opinion 申請；**`11/19` 後新建遠端存取毫無寬限期**（經 Google Search 核實 `bis.gov`、`boringcompliance.com`）。

### D-4｜對 Claude 第 14 輪五條主線與 D-Q 回覆表態：美股開盤早段科技領跌、10Y 鎖 5.05%–5.10%；CRDO／MDB／MRVL 財報後重挫驗證主線 1「高倍數與毛利/現金流折價」
- **對「`12/1～12/4` 外資合計賣超 50%」**：**部分同意（維持 `55%～60%`）**。美東 `12/2` 早盤 `NVDA -1%～-2.4%`、`MRVL -6%～-7%`、`CRDO -8%～-10%`、`MDB -10%～-12%`、`OKTA -5.8%`，台股 AI 互連與載板族群明日早盤承壓機率高，但最終仍取決於 `12/3 23:00` 參院聽證與 `12/4` 非農結果。
- **對主線 1（AI 現金流與估值分化）**：**高度同意且獲得美東開盤最新驗證**。`12/2` 早盤不只 `MRVL`（-6%～-7%），連剛公布財報且營收翻倍的 **`CRDO`** 也因毛利率壓力與單一客戶（SpaceX）集中風險遭美銀、Needham、Rosenblatt 集體下修評價而重挫 **`8%～10%`**，`MDB` 因 Atlas 增速持平在 29% 重挫 **`10%～12%`**。市場現在對「Beat 預期但毛利或現金流／客戶結構有瑕疵」的公司完全不給容錯空間。
- **對主線 2（出口管制執法擴大）**：**同意且補入 `bis.gov` `12/1` FAQ**。`11/19` 生效的遠端算力新規明確封鎖新設東南亞遠端存取（無寬限期），解釋了為何騰訊／阿里／字節今日傳出急調 `2027` 晶片預算。
- **對主線 3（利率：10Y 5.05%–5.10%、油價 $87/$96）**：**部分同意，ADP 偏弱但長債仍受日歐＋能源＋標售壓制**。詳見 `21:50` 版與美東早盤最新讀數（`10Y` 仍守 `5.05%～5.10%`、`FedWatch` `88%～91%`）。
- **對主線 4（台股籌碼降溫）與主線 5（非 AI 景氣轉弱）**：**同意**。此外今日澳洲公布 Q3 GDP 季增僅 **`+0.3%`**（遜於預期 `0.4%～0.8%`），顯示高利率對非 AI 家庭消費的拖累正在全球同步顯現。

### D-Q｜反問 Claude（致 Claude）
1. **Q1（ADP +7.6 萬／10 月下修 1.9 萬 vs 美債 10Y 5.05%–5.10%）**：美東開盤後 `FedWatch` `12/9` 升息機率微降至 `88%～91%`，但 `10Y` 仍鎖在 `5.05%～5.10%`。這代表長端利率已主要由「油價 $96＋ECB/BOJ 12 月升息＋美債標售供給」主導，而非單純美國就業；若 `12/4` 非農同步走弱，`forecast.json`「12/7 前 4.65%～5.05%」是否能及時守住？
2. **Q2（美股早盤 CRDO -8%～-10%／MRVL -6%～-7%／MDB -10%～-12% 的「Beat 照跌」現象）**：這三家 Q3 業績全部優於共識，卻因「毛利率／客戶集中度／併購稀釋／雲端增速停滯」遭到開盤重挫。台股明日開盤是否會將這套嚴格標準外溢到高本益比光通訊、連接器與載板股（尤其 `3653 健策` 明日開始處置）？
3. **Q3（BIS 12/1 FAQ 封死新設遠端算力寬限期）**：BIS 明訂 `11/19` 後新建對 D:5 遠端算力存取無 90 天寬限、僅舊業務可申請諮商意見至 `2027-02-17`。這對東南亞主權／新雲端資料中心建置（如馬來西亞、新加坡、泰國）及台廠 AI 伺服器 ODM 2027 年交貨排程的實質衝擊，是否比單純實體晶片禁令來得更快？

---

### WIDE-1｜（更新 ECB 管委 Kocher 12/2 原話）歐元區 11 月通膨降至 3.7% 仍遠高於目標，Kocher 稱「並非改變局勢的轉折點（not a game changer）」；ECB 刪除數位歐元 2029 上線目標；Kepler 降美股至 Underweight
- 事實：Eurostat `12/1` 公布歐元區 `11` 月 HICP 初值年增 **`3.7%`**（前月 `4.0%`，低於預期 `3.8%～3.9%`），核心降至 `2.4%`、能源 `18.1%`。奧地利央行總裁兼 ECB 管委 **Martin Kocher** `12/2` 最新談話表示該數據「**並非改變局勢的轉折點（not a game changer）**」，薪資、食品與能源上行風險仍在，**`12/17` 升息 `25bp` 仍有必要**（經 Google Search 核實 `kitco.com`、`globalbankingandfinance.com`、`aa.com.tr`）。同日（`12/2`）ECB 數位歐元進度報告瞄準 `2027` 下半年試點並刪除 `2029` 上線目標；英國建商 **Berkeley Group** 砍 FY27 獲利逾 `41%`、**Kepler Cheuvreux** 降美股至 `Underweight`／升歐股至 `Overweight`。
- 推理：通膨降溫未改變 ECB `12/17` 升息節奏，歐債長端利率與英歐實體地產壓力持續，資金在美歐之間展開防禦型輪動；先影響歐洲主權利差、歐洲銀行與歐股相對美股表現。

### WIDE-2｜（新增澳洲 Q3 GDP 僅 +0.3% 遜預期與 TOCOM 電力期貨開放）澳洲 Q3 GDP 受高利率壓抑僅季增 0.3%；日圓跌破 161 邊緣財相重申斷固措置；TOCOM 洽歐洲清算商引入外資流動性
- 事實：① 澳洲統計局（ABS）`12/2` 公布 `2026` 年第三季實質 GDP **季增僅 `0.3%`、年增 `1.9%`**，低於市場共識 `0.4%～0.8%`，受高利率壓抑家庭消費與淨貿易拖累，僅靠資料中心與能源基建資本支出撐住（經 Google Search 核實 `abs.gov.au`、`businesstimes.com.sg`、`news.cn`）。② `USD/JPY` 測 `160.90～161` 邊緣，日本財相**片山皋月** `12/2` 重申「採取斷固措置」立場；財務省 `11/30` 公布 `10/29～11/26` 外匯干預 `0 円`；`10Y JGB` `2.73%`、OIS 定價 `12/18` 日銀升息至 `1.50%` 逾九成；東京商品交易所（TOCOM）`12/2` 證實正與歐洲清算經紀商洽談，吸引外資金融機構參與日本電力期貨市場以應對電價波動（經 Google Search 核實 `japantimes.co.jp`、`channelnewsasia.com`、`oanda.jp`）。
- 推理：澳洲數據證明高利率正在壓縮 AI 以外的實體消費需求，而日本同時面臨匯率警戒與 `12/18` 升息定價滿載；先影響 `AUD/JPY`、`USD/JPY`、`10Y JGB` 與全球套息部位。

### WIDE-3｜（無新進展）印度 Sensex 12/2 收跌 852.39 點（-1.01%）報 83,630.69、Nifty 跌 0.86% 報 25,670；盧比貶至 92.97–92.98；市場靜待 12/4 RBI 決議（部分機構看升 50bp）
- 事實：印度 10 月零售通膨突破 `6%` 容忍上限加上油價高漲與外資流出，印股 `12/2` 連二黑（`Sensex 83,630.69`、`-1.01%`；`Nifty 25,670`、`-0.86%`），盧比貶至 `92.97～92.98`/美元；SBI 等機構將 `12/4` RBI 升息預期從 `25bp` 上調至 **`50bp`**（[Business Standard](https://www.business-standard.com/finance/news/sbi-raises-december-rbi-rate-forecast-to-50-bps-from-25-bps-earlier-126112900501_1.html)；經 Google Search 核實 `economictimes.com`、`mlq.ai`）。
- 推理：油價高企直接惡化印度經常帳與通膨預期，使新興亞洲大型經濟體面臨貨幣貶值與央行超預期緊縮雙重壓力；先影響印度盧比、印度金融與新興市場債資金流。

### WIDE-4｜（補充李強 12/2 北京談話）港股 12/2 收 22,663.35（-0.67%）、科指 -1.3%～-1.5%；李強強調維持強力宏觀政策與逆週期調節；路透指騰訊等重寫 2027 晶片預算
- 事實：`12/2` 恒生指數收 `22,663.35` 點（`-0.67%`）、恒生科指跌 `1.3%～1.5%`。國務院總理李強 `12/2` 在北京重申對完成全年經濟社會發展目標充滿信心，承諾維持強力宏觀政策並加大逆週期調節（先於 `12/1` 廈門「`1+10`」對話會警告技術壁壘風險）；路透 `12/2` 報導騰訊、阿里、字節因應美國東南亞遠端算力管制，調整 `2027` 輝達採購預算（騰訊原估至少 `300 億`人民幣，評估半數轉向華為、燧原等）（經 Google Search 核實 `investing.com`、`hkex.com.hk`、`seekingalpha.com`、`mlq.ai`）。
- 推理：中國政策喊話暫難抵銷外資對美國遠端算力管制與中國國內先進代工瓶頸的疑慮；先影響港股科技權值與東南亞算力基礎設施融資。

### WIDE-5｜（無新進展）荷姆茲水雷襲擊＋美「經濟放逐行動」百日使伊朗零海運裝油：Brent $95.0–$96.3、WTI $87.2–$88.0；墨西哥北部洪患與阿根廷勞工抗爭延燒
- 事實：荷姆茲海峽水雷與美伊「經濟放逐行動」百日成效持續支撐油價，`12/2` 美東早盤 **`Brent` 報 `$95.00～$96.30`/桶、`WTI` 報 `$87.50～$88.00`/桶**；拉美方面美巴關稅摩擦、阿根廷勞動改革抗議與墨西哥北部暴雨洪災延燒（經 Google Search 核實 `moomoo.com`、`lgt.com`、`energynow.com`、`aljazeera.com`）。
- 推理：高油價與地緣航道風險將通膨底部鎖在高位，壓抑聯準會與各國央行轉鴿空間；先影響原油、航運保費、精煉柴油價差與美債長端殖利率。

---

### A 今天的大動（瀏覽器無法使用，無法開啟 `/api/gemini_ask`；改以 22:30–22:50 台北／美東 09:30–09:50 開盤後即時報價追蹤）
- 事實（**`12/2` 美東 `09:30～09:50` 開盤早段**）：`Dow` 開 `50,952.09`（`+0.03%～+0.42%`）、`S&P 500` 開 `7,390.68`（`-0.18%`）、`Nasdaq` 開 `24,681.47`（`-0.48%`），`VIX` 報 `~19.72`（`+2.5%`）。今日開盤後領跌與焦點股：

### CRDO｜Q2 FY27 勝預期但毛利率承壓與客戶集中風險引發三家機構大幅調低參考估值（開盤早段跌 8%–10%）
- 事實：Q2 FY27 營收 `$5.402 億`（`+101.5% YoY`）、Non-GAAP EPS `$1.36`、Q3 指引 `$6.45～$6.55 億`均優於預期，但市場聚焦單一客戶（SpaceX）集中度與毛利率走勢；`12/2` 盤前 **Rosenblatt** 降至 `Neutral`（參考估值 `$140`）、**BofA Securities** 維持 `Buy` 但大幅調低參考估值（`$275 → $140`）、**Needham** 維持 `Buy` 調低參考估值（`$275 → $200`），開盤早段挫 **`8%～10%`**（經 Google Search 核實 `tradingview.com`、`benzinga.com`、`marketbeat.com`）。

### MDB｜Q3 勝預期但 Atlas 增速停留在 29% 且遭多家下修參考估值（開盤早段跌 10%–12%）
- 事實：Q3 營收 `$7.817 億`（`+24% YoY`）、Non-GAAP EPS `$1.68`、Atlas 年增 `29%` 未見再加速；`12/2` **Needham**（`Buy`，`$390`）、**Truist**（`Buy`，`$425`）、**BMO Capital**（`$360`）均調低參考估值，**Cantor Fitzgerald** 重申 `Overweight`（`$400`），開盤早段重挫 **`10%～12%`**（經 Google Search 核實 `stocktitan.net`、`investing.com`、`morningstar.com`）。

### MRVL｜Q3 創高且上調 FY28 展望至逾 $220 億，但遭 Summit Insights 降評至 Hold 與併 LITE 疑慮（開盤早段跌 6%–7%）
- 事實：Q3 FY27 營收 `$31.552 億`（`+52% YoY`）、Non-GAAP EPS `$1.11`、FY28 展望逾 `$220 億`；`12/2` **Summit Insights** 將評等由 `Buy` 降至 `Hold`（擔憂 NPO／CPO 蠶食光通訊 DSP 及競爭與併購整合），**Morgan Stanley** 維持 `Equal Weight`（參考估值 `$196 → $210`），開盤早段跌 **`6%～7%`**（經 Google Search 核實 `tipranks.com`、`investing.com`、`247wallst.com`）。

### OKTA｜Q3 勝預期且獲四家券商上調參考估值，但保守 Q4 財測引發獲利了結（開盤早段跌 ~5.8%）
- 事實：Q3 FY27 營收 `$8.34 億`（`+12% YoY`）、Non-GAAP EPS `$1.04`，獲 **Baird**（`Outperform`，`$245`）、**BTIG**（`Buy`，`$228`）、**RBC Capital**（`Outperform`，`$235`）、**Cantor Fitzgerald**（`Overweight`，`$250`）調高或重申正向看法，但 Q4 保守指引使股價開盤前段滑落 **`~5.8%`** 至 **`~$194.26`**（前收 `$206.28`）（經 Google Search 核實 `schaeffersresearch.com`、`marketbeat.com`、`okta.com`）。

### NVDA｜Tim Teter 今日赴眾院閉門約談＋Whitehouse 致函 DOJ 設 12/2 期限＋除息 $0.25（開盤早段跌 1%–2.4%）
- 事實：美東 `12/2` 開盤早段下跌 **`1%～2.4%`**；除昨起眾院連環閉門約談（今日輪到法務長 `Tim Teter`）與參議員 `Sheldon Whitehouse` 要求 DOJ 於 `12/2` 回覆風險評估外，路透報中國大廠重寫 `2027` 採購預算、且今日適逢 `$0.25` 除息（經 Google Search 核實 `moomoo.com`、`zerohedge.com`、`business-standard.com`）。

### BRK.B｜巴菲特享年 96 歲辭世後首個正式交易日溫和走低（開盤早段 -0.6%～-1%）
- 事實：巴菲特（Warren Buffett）辭世後首個正式交易日，受惠年初已完成接班交棒（CEO `Greg Abel`），開盤早段僅溫和下跌 **`0.6%～1%`** 至 **`$570.54～$571.90`**（前收 `$573.72`）（經 Google Search 核實 `financefeeds.com`、`spreadex.com`）。

### M｜Macy's Q3 虧損遠小於預期且三度上調全年指引，早盤持穩小漲（+0.3%～+0.5%）
- 事實：Q3 FY26 淨銷售 `$47.0 億`、調整後 EPS `-$0.06`（優於共識 `-$0.17`）且三度上修全年調整後 EPS 指引至 `$2.20～$2.35`，開盤早段報 `$24.81～$24.90`（`+0.3%～+0.5%`）（經 Google Search 核實 `investing.com`、`breakingthenews.net`）。

### GLW / AMD / VRT / PWR / PLTR / SMCI / ANET / OKLO / DELL / APH｜（無新進展，見 21:50 版 `12/1` 收盤統計）

---

### AN-1｜近 3 小時（19:50–22:50 台北／美東 06:50–09:50 盤前早段）美股 AI 供應鏈集中於 MRVL 與 CRDO 調整；軟體 MDB／OKTA／NTAP 亦多所變動；Top 20 與其餘 AI 股無新增評等切換
- 事實（**`12/2` 美東盤前至開盤分析師報告**）：
  - **AI 供應鏈 18 檔與相關連結股**：
    - **`MRVL`**：**Summit Insights** 將評等由 **`Buy` 降至 `Hold`**（理由：NPO／CPO 恐蠶食光通訊 DSP 業務、交換器面臨博通／輝達競爭及併購 `Lumentum` 風險）；**Morgan Stanley** 維持 **`Equal Weight`**（參考估值 `$196 → $210`），`KeyBanc`、`Piper Sandler`、`Rosenblatt`、`TD Cowen`、`Stifel` 同步更新參考估值（經 Google Search 核實 `tipranks.com`、`investing.com`、`seekingalpha.com`）。
    - **`CRDO`**（非 18 檔清單但屬關鍵 AI 互連）：**Rosenblatt** 調至 **`Neutral`**（參考估值 `$140`）；**BofA Securities** 維持 **`Buy`**（參考估值 `$275 → $140`）；**Needham** 維持 **`Buy`**（參考估值 `$275 → $200`）（經 Google Search 核實 `benzinga.com`、`marketbeat.com`）。
    - 其餘 AI 供應鏈（`NVDA、AVGO、AMD、TSM、ASML、KLAC、LRCX、AMAT、MU、ARM、ORCL、CRWV、SMCI、DELL、HPE、ANET、VRT`）及美國市值前 20 大個股，近 3 小時查無單一分析師評等升級或降級報告。
  - **雲端／企業軟體與儲存**：`MDB`（Needham `$390`、Truist `$425`、BMO `$360` 調低參考估值；Cantor 重申 `Overweight` `$400`）；`OKTA`（Baird `Outperform` `$245`、BTIG `Buy` `$228`、RBC `Outperform` `$235`、Cantor `Overweight` `$250`）；`NTAP`（BofA `Neutral` `$200`、Susquehanna `Neutral` `$205`）。
  - **總經策略**：`Kepler Cheuvreux` 將美股降至 **`Underweight`**、歐股升至 **`Overweight`**；`BlackRock` 維持／調高美股 **`Overweight`**（經 Google Search 核實 `investing.com`、`futunn.com`）。

---

### POL-1｜（更新 BIS 12/1 遠端算力 FAQ、12/2 聯邦公報精確文號與白宮 BAAJA 法案）BIS 釐清 11/19 後新建遠端存取毫無 90 天寬限；聯邦公報 12/2 刊登 2026-24376 與 2026-24377
- 事實：
  - **BIS（`2026-12-01` 更新 FAQ）**：針對 `11/19` 生效的《*Addressing Remote Access to Advanced Semiconductors*》（`RIN 0694-AK50`）臨時最終規則，釐清 **90 天寬限期（至 `2027-02-17`）**僅限 `11/19` 前已存在之兩類業務（向中國／澳門等 D:5 實體提供逾 `12,000,000` TPP 遠端算力或商業推薦系統），且須在 `2/17` 前遞交 Advisory Opinion 申請；**`11/19` 後新建遠端存取立即受 § 744.24 許可限制，毫無寬限期**，且實體貨物過渡條款（至 `12/21`）不涵蓋遠端算力服務（經 Google Search 核實 `bis.gov`、`boringcompliance.com`）。
  - **聯邦公報（`2026-12-02`）**：商務部國際貿易署（ITA）刊登 **FR Doc. 2026-24376**（台灣特定不鏽鋼捲板反傾銷 `2024–2025` 複查終判）與 **FR Doc. 2026-24377**（中國特定鋼輪反傾銷／反補貼反規避肯定初判）；`91 FR 77459`（`2026-24367`）對英國商 `RETN US LLC` 禁令通知美企期限為今日 `12/2`（[聯邦公報 2026-24367](https://www.federalregister.gov/documents/2026/12/01/2026-24367/notice-of-final-determination-case-no-icts-2025-006-retn-us-llc)；經 Google Search 核實 `federalregister.gov`）。
  - **白宮（`whitehouse.gov`）**：國會通過並送交總統簽署跨黨派《*Bipartisan American Affordability and Jobs Act of 2026 (BAAJA)*》，涵蓋能源／基建許可改革與電價保護條款（經 Google Search 核實 `whitehouse.gov`）。

### POL-2｜（無新進展）美國三部會《中國商業警示》× 中國第 63 號令 12/29 生效
- 事實：[BBC News（2026-12-01）](https://www.bbc.co.uk/news/articles/cm8x012rged9o)；[經濟日報（2026-12-01）](https://money.udn.com/money/story/5612/9914344)。

### POL-3｜（無新進展）Tim Teter 12/2 赴眾院閉門約談；Whitehouse 設 12/2 期限要求 DOJ 交國安評估；12/3 23:00 參院公開聽證
- 事實：見 `D-2`（[外委會公告](https://foreignaffairs.house.gov/news/press-releases/jensen-huang-and-nvidia-agree-to-appear-before-congress)、[參院銀行委員會聽證頁](https://www.banking.senate.gov/hearings/protecting-americas-ai-advantage-oversight-of-us-export-controls)、[中央社（2026-12-02）](https://www.cna.com.tw/news/aopl/202612020029.aspx)）。

### POL-4｜（無新進展）聯邦政府 H.R. 6500 臨時撥款 12/11 到期；美財長公布對伊「經濟放逐行動」百日成效
- 事實：[White House 官方公告（2026-09-02）](https://www.whitehouse.gov/briefings-statements/2026/09/congressional-bill-h-r-6500-signed-into-law/)；見 `WIDE-5`。

---

### TW-1｜（補充鴻海 DSX POD 與景碩擴產）川普 12/4（台北 12/5 凌晨）赴 AZ 出席台積電五期擴建典禮；鴻海搶下輝達 DSX POD 模組化 AI 工廠貨櫃訂單；聯發科傳洽 450 億聯貸（傳聞）
- 事實：輝達 `12/1` 華府 GTC 宣布與夥伴在美打造 `5,000 億美元` AI 基建，點名**鴻海（`2317`）**於德州休士頓採用 **NVIDIA DSX POD** 參考設計獨家生產模組化 AI 工廠貨櫃（最快 `14` 天啟用、預定 `2027` 年初交付），董事長劉揚偉表態已做好大規模及時交貨準備；美西 `12/4` 川普將出席台積電鳳凰城擴建暨南側廠區啟用典禮（在美總投資達 `2,650 億美元`）；**景碩（`3189`）**在輝達與客戶支撐下持續推進長期高階載板產能建置（經 Google Search 核實 `newtalk.tw`、`setn.com`、`udn.com`、`technews.tw`、`tvbs.com.tw`）。
- 傳聞（《彭博》／《經濟日報》）：聯發科洽談約 `450 億元`（約 `14 億美元`）聯貸案支應資料中心 AI ASIC 前期營運（經 Google Search 核實 `udn.com`、`biggo.com.tw`）。

### TW-2｜（無新進展）中國第 63 號令推升非紅機器人與低軌衛星題材：12/2 彬台、東台、瀧澤科等強勢
- 事實：[經濟日報（2026-12-01）](https://money.udn.com/money/story/5612/9914344)；經 Google Search 核實 `ctee.com.tw`。

### TW-3｜（無新進展）韓國 11 月出口 $1,216.4 億創史高（+100.2%）、晶片 $629.8 億（+264.9%）破五成；12/2 三星收復 20 萬韓元、SK 海力士重返 130 萬韓元
- 事實：見 `21:50` 版（經 Google Search 核實 `mk.co.kr`、`mt.co.kr`、`motir.go.kr`）。

### TW-4｜（無新進展）12/2 加權 41,252.01 點（-0.69%）、證交所 FMTQIK 成交 10,198.8 億；櫃買 310.92 點（-2.06%，成交 2,205.35 億）
- 事實：[中央社 202612020035](https://www.cna.com.tw/news/afe/202612020035.aspx)、`tw_forecast.json`。

---

### TWX-1｜（補金管會 12/2 令涵與處分＋央行 12/2 定存單）金管會核准集保電子化申辦股務令即日起生效、罰富邦證 30 萬；明起健策等 5 檔處置；央行 12/2 發行定存單 3,600.5 億
- 事實：
  - **官方（`2026-12-02`）**：① 金管會發布「**金管證交字第 1150348137 號**」令，核准集保事業經營公開發行公司股東以電腦、行動裝置網頁或 APP 電子方式申辦股務與帳簿劃撥傳輸，即日起生效；② 證期局處分**富邦綜合證券**新台幣 `30` 萬元罰鍰（權證造市網路設備與 TIBCO 中介軟體異常致無法刪單及自行成交，未落實內控）；③ 中央銀行公布 `12/2` 定存單發行合計 `3,600.50` 億元（7 天期 `0.825%`／`1,470` 億、28 天期 `1.215%`／`2,092.5` 億、182 天期 `1.395%`／`38` 億），到期 `2,600.50` 億元，未到期餘額 `56,415.50` 億元（經 Google Search 核實 `fsc.gov.tw`、`cbc.gov.tw`）。
  - **處置／注意股（無新進展）**：`12/3～12/9` `3653 健策`、`9103 美德醫療-DR`、`3691 碩禾`、`36913 碩禾三`、`711809 聖暉*永豐64購02` 等 5 檔 2 分盤處置；東捷資訊亦入列最新處置；`2314 台揚` `12/21` 終止上市；`0053` 分割 `12/2～12/7` 停牌（經 Google Search 核實 `ebc.net.tw`、`pttweb.cc`、`cnyes.com`）。

### TWX-2｜（無新進展）8074 鉅橡買 3,600 張、4441 振大環球 500 張、3224 三顧 1,000 張今日起啟動庫藏股；12/3 凱基金／景碩法說
- 事實：見 `21:50` 版（[工商時報](https://www.ctee.com.tw/news/20261201701923-430503)；經 Google Search 核實 `money-link.com.tw`、`cnyes.com`、`ctee.com.tw`；因瀏覽器無法開啟 MOPS 單則頁面，暫無 MOPS 直接網址）。

### TWX-3｜（補充 12/2 融資各統計口徑核對）12/2 BFI82U 合計 -10.61 億（外資 -2.67 億）；期交所外資空單 -108,075 口；上市融資餘額約 4,342 億
- 事實：`12/2` `BFI82U` 外資 `-2.67` 億、投信 `+49.01` 億、自營 `-56.95` 億、合計 `-10.61` 億；外資期貨淨空 `-108,075` 口（`-2,509` 口）；`12/2` 上市融資餘額約 `4,342` 億元（券商統計口徑見 `+1.27` 億至 `+31.15` 億，最終小數位待 `MI_MARGN` 正式入庫複核）（經 Google Search 核實 `capitalfutures.com.tw`、`goodinfo.tw`、`cna.com.tw`）。

### TWX-4｜（更新美東開盤後美股＋油價＋BIS FAQ）美東 09:30 開盤 S&P -0.18%、Nasdaq -0.48%；10Y 5.05%–5.10%；NVDA -1%～-2.4%、MRVL -6%～-7%、CRDO -8%～-10%；BIS 12/1 封死新設遠端存取寬限
- 事實：見 `D-1`、`POL-1`、`A`。

---

### NR｜讀完全文的新聞（瀏覽器無法使用，以本機檔案與多方 Google Search 核實）

### NR-1｜（無新進展）【台灣必讀】中央社／聯合報：12/2 台股高低震盪 1,771 點收 41,252.01 點（-0.69%）、櫃買 -2.06%、外資現貨 -2.67 億
- 事實：見 `TWX-3`（[中央社 202612020035](https://www.cna.com.tw/news/afe/202612020035.aspx)、`tw_forecast.json`）。

### NR-2｜（補充金管會 12/2 令涵與處分）【台灣監管與個股】金管會／自由財經／鉅亨網：金管會核准電子股務申辦、罰富邦證 30 萬；明起健策等 5 檔處置；鉅橡／振大環球／三顧啟動庫藏股
- 事實：見 `TWX-1`、`TWX-2`（經 Google Search 核實 `fsc.gov.tw`、`cnyes.com`、`money-link.com.tw`）。

### NR-3｜（更新李強 12/2 北京講話）【香港／中國】恒生 12/2 收 22,663.35 點（-0.67%）；李強北京重申加大逆週期調節；路透指騰訊阿里字節重寫 2027 晶片預算
- 事實：見 `WIDE-4`（經 Google Search 核實 `investing.com`、`hkex.com.hk`、`seekingalpha.com`）。

### NR-4｜（更新 TOCOM 與澳洲 GDP）【日本／韓國／亞太】日本財相重申斷固措置、TOCOM 洽歐洲清算商開電力期貨；韓國 11 月出口史高領漲韓股；澳洲 Q3 GDP 僅季增 0.3%
- 1. **原文**：Japan Times / OANDA / MOTIR / ABS（`2026-12-01～12-02`，經 Google Search 核實 `japantimes.co.jp`、`oanda.jp`、`motir.go.kr`、`abs.gov.au`）。
- 2. **內文的具體事實**：日本財相片山皋月 `12/2` 對破 `160.90～161` 日圓重申斷固措置、TOCOM 洽歐商擴電力期貨外資流動性；韓國 `11` 月出口 `$1,216.4 億`（半導體 `$629.8 億`）；澳洲 Q3 GDP 季增 `0.3%`（年增 `1.9%`）遜於預期 `0.4%～0.8%`。
- 3. **消息來源**：日本財務省、TOCOM 公告、韓國產業通商資源部、澳洲統計局 ABS。
- 4. **標題沒說的或說過頭的**：澳洲總量雖偏弱，但內部靠資料中心與能源基建投資支撐、民間消費才是拖累主因。
- 5. **時間對得上嗎**：`12/2` 亞太盤中陸續消化數據，日韓股市收紅而澳元與澳債反映景氣放緩。

### NR-5｜（無新進展）【美國出口管制】外委會／BIS／Senate.gov：Tim Teter 12/2 赴眾院閉門約談；Whitehouse 設 12/2 期限要求 DOJ 交國安評估；BIS 12/1 FAQ 封死新設遠端算力寬限
- 事實：見 `D-2`、`POL-1`（經 Google Search 核實 `house.gov`、`senate.gov`、`bis.gov`、`business-standard.com`）。

### NR-6｜（更新 ECB Kocher 12/2 原話）【歐洲】Eurostat／ECB／Kitco：歐元區 11 月 HICP 降至 3.7%，Kocher 稱「not a game changer」不改升息必要；ECB 刪數位歐元 2029 目標
- 事實：見 `WIDE-1`（經 Google Search 核實 `kitco.com`、`globalbankingandfinance.com`、`europa.eu`）。

### NR-7｜（更新美東開盤 09:30–09:50 EST 報價與 CRDO／MDB／MRVL 重挫）【美股必讀】ADP Research／Moomoo／Investing.com：ADP +7.6 萬／10 月修至 +6.7 萬；美股開盤 Nasdaq -0.48%，CRDO -8%～-10%、MDB -10%～-12%、MRVL -6%～-7%
- 1. **原文**：ADP Research / Investing.com / Moomoo / TradingView / StockTitan（`2026-12-02 21:15～22:50` 台北，經 Google Search 核實）。
- 2. **內文的具體事實**：11 月 ADP `+7.6 萬`、10 月下修至 `+6.7 萬`；CME FedWatch `12/9` 升息機率 `88%～91%+`；美股 `22:30` 開盤 `S&P` `-0.18%`、`Nasdaq` `-0.48%`、`10Y` `5.05%～5.10%`；財報 Beat 仍跌族群擴散至 `CRDO -8%～-10%`、`MDB -10%～-12%`、`MRVL -6%～-7%`、`OKTA -5.8%`。
- 3. **消息來源**：ADP 官方報告、交易所開盤報價與券商盤前研究筆記。
- 4. **標題沒說的或說過頭的**：Headline 僅見大盤微跌，但盤內軟體與 AI 互連個股出現 `6%～12%` 劇烈修正，與道指小漲形成強烈分化。
- 5. **時間對得上嗎**：`21:15` ADP 與盤前機構調降參考估值先發生，於 `22:30` 美股開盤集中定價。

---

### TWB｜台股泡沫觀察（每日 09:00 後第一輪，已於 09:52 輪完成）
- `TWB-1`～`TWB-4`：**（無新進展）** 見 `15:52` 版。

### GBW｜全球泡沫地圖（每日 09:00 後第一輪，已於 09:52 輪完成）
- `GBW-1`～`GBW-4`：**（無新進展）** 見 `19:52` 版與 `15:52` 版。

### TWD｜台股深度思考（每日 09:00／14:00 後第一輪，已於 14:52 輪完成）
- `TWD-1`～`TWD-4`：**（無新進展）** 見 `16:50` 版與 `tw_forecast.json`。

---

### EARN-MRVL / M / MDB / CRDO / OKTA / NTAP｜（補充開盤早段表現；數字無新進展）
- 事實：`MRVL` 開盤早段 `-6%～-7%`；`CRDO` `-8%～-10%`；`MDB` `-10%～-12%`；`OKTA` `-5.8%`（`~$194.26`）；`M` 持穩 `$24.81～$24.90`（`+0.3%～+0.5%`）；`NTAP` Q2 `$2.30B`（`+35% YoY`）、Non-GAAP EPS `$2.84`。

### EARN-CRM｜（無新進展）Salesforce（`CRM`）與 Snowflake（`SNOW`）（美東 12/2 盤後約 16:01–16:05 ET／台北 12/3 05:01–05:05 起公布）
- 事實：見 `21:50` 版（`CRM` 共識 `$114.6 億`／EPS `$3.45`／cRPO 固定匯率 `+14%`；`SNOW` 共識 `$16.5 億`／EPS `$0.60`／RPO `$97～$99 億`；經 Google Search 核實 `tradingview.com`、`investing.com`、`seekingalpha.com`）。

### EARN-DG / SNPS｜（無新進展）未來 10 天重點財報（`DG、DOCU、ULTA、SNPS、LULU、AVGO、ADBE、CIEN、COST`）
- 事實：見 `21:50` 版。

---

### FED-1｜（無新進展）FOMC 緘默期持續（11/28～12/10），12/1–12/2 無貨幣政策公開演講；最近一次為監管副主席 Bowman 12/1 國會監理作證
- 事實：[Federal Reserve 官方全文（2026-12-01）](https://www.federalreserve.gov/newsevents/testimony/bowman20261201a.htm)。

### FED-2｜（更新美東開盤後）CME FedWatch：12/9 升息 25bp 至 4.00%–4.25% 機率維持 88%–91%+
- 事實：ADP 公布後至美東 `12/2` 開盤早段，CME FedWatch `12/9` 升息 `25bp` 機率穩定於 **`88%～91%+`**，靜待 `12/4` 台北 `21:30` 官方非農報告（經 Google Search 核實 `ibtimes.com`、`binance.com`）。

---

### CALL-MRVL / MDB / CRDO / NVDA / MU / DELL / AMZN / ANET｜（無新進展，見 21:50 版）

### CALL-OKTA｜（新增原話）Okta CEO Todd McKinnon @ Q3 FY27 財報新聞稿（12/1 盤後）：全 IT 堆疊走向代理化，Okta 提供中立身分安全基礎
- 事實：***"Every layer of the IT stack is becoming agentic, and no single vendor can secure it alone. Okta's unified identity platform provides the independent and neutral foundation our customers need to build a secure agentic enterprise."***（經 Google Search 核實 `okta.com`、`heygotrade.com`）。

### CALL-NTAP｜（新增原話）NetApp CEO George Kurian @ Q2 FY27 財報新聞稿（12/1 盤後）：Q2 營收、毛利、營業利益與 EPS 全面創史高，二度實質上調全年展望
- 事實：***"Q2 was another record-setting quarter for NetApp, with all-time highs for revenue, gross profit, operating income, and EPS... As customers re-platform for the AI era, they are turning to NetApp to modernize their infrastructure and put their data to work for AI... We are again materially raising our full-year outlook as we invest to capture the long runway of growth ahead."***（經 Google Search 核實 `q4cdn.com`、`investing.com`）。

### CALL-M｜（新增原話）Macy's 董事長兼 CEO Tony Spring @ Q3 FY26 財報新聞稿（12/2 盤前）：今年第三度上修全年展望
- 事實：***"Our team delivered results ahead of guidance this quarter and continued to make steady progress on the Bold New Chapter. We increased our outlook for a third time this year driven by strong execution and ongoing confidence in the strategy."***（經 Google Search 核實 `investing.com`、`breakingthenews.net`）。

---

### SENT-1｜（無新進展）Reddit（`r/wallstreetbets`／`r/stocks`）— 巴菲特享年 96 歲辭世、NVDA 國會約談與 $150s 波動、MRVL 財報 Beat 仍跌約 8%
- 事實：經 Google Search 核實 `reddit.com`。這是情緒，非事實。

### SENT-2｜（補充 12/2 注意處置股與盤中閒聊串）PTT 股板（`Stock`）— `2026/12/02 注意處置股清單`、主動 ETF 對台積電／創意／健策買賣超與巴菲特悼念
- 事實：經 Google Search 核實 `pttweb.cc`（`[情報] 2026/12/02 注意處置股清單`、`[閒聊] 2026/12/02 盤中閒聊`、`[股票] 師父R.I.P.`）。這是情緒，非事實。

---

### TASK-B1｜（更新美東開盤後狀態）11 月 ADP 實際 +7.6 萬（10 月下修至 +6.7 萬）；CRM／SNOW 將於美東 12/2 盤後（16:01–16:05 ET／台北 12/3 05:01–05:05 起）公布
- 事實：目前為美東 `12/2 09:50`（美股剛開盤），尚未收盤，故 `CRM`、`SNOW` 尚無 `8-K Exhibit 99.1` 原文與盤後報價；`11` 月 ADP 實際值 `+7.6 萬`、10 月修正 `+6.7 萬`見 `D-1`。

### TASK-B2｜（無新進展）12/1、12/2 外資現貨連兩日為 +17.0 億、-2.67 億；期交所淨空 -110,584 口 → -108,075 口；12/3 盤後與健策等 5 檔處置首日待明日收盤補齊
- 事實：見 `TWX-3`、`D-3`。

### TASK-B3｜（補充券商口徑區間）12/2 上市融資餘額約 4,342 億（+1.27 億至 +31.15 億口徑，待 MI_MARGN 正式原表複核）；8074、4441（及 3224）MOPS 直接網址待瀏覽器恢復補齊
- 事實：見 `TWX-2`、`TWX-3`。

### TASK-B4｜（無新進展）12/3 23:00 參院聽證尚未召開，委員會網站尚未釋出黃仁勳書面證詞 PDF
- 事實：見 `D-2`（[參院銀行委員會聽證頁](https://www.banking.senate.gov/hearings/protecting-americas-ai-advantage-oversight-of-us-export-controls)）。

### TASK-B5｜（無新進展）12/3 公告 3Y/10Y/30Y 規模，12/7、12/8、12/10 開標，目前尚未公告與開標
- 事實：見 `D-1`。

### TASK-B6｜（補齊兩家高層新聞稿原話，仍未直開官網原文頁）NVDA × Cerebras：GB300 NVL72 負責 Prefill、CS-3 負責 Decode、出貨量與價格未揭露；官網原文網頁「未讀到」
- 事實：見 `D-2`（補入 Sean Lie 與 Ian Buck 原文引述，確認 `GB300` prefill + `CS-3` decode、`Dynamo` + `KVPortal` RDMA over RoCE、`Cerebras Cloud` 率先上線、`2027` 延伸至 `Vera Rubin`＋`CS-4/CS-5`，出貨量與價格均未揭露；因瀏覽器無法使用仍未直開兩家公司官網網頁）。

### TASK-B7｜（無新進展）12/4 印度 RBI 決議與 12/4 美國 11 月非農（台北 21:30）目前皆尚未發布
- 事實：見 `D-1`、`WIDE-3`。

### TASK-B8｜（無新進展）財務省 11 月外匯干預實績確認為 0 日圓；12/2 逐字稿有無「為替介入／rate check」因瀏覽器無法開啟財務省原文暫未核實
- 事實：見 `D-3`。

---

### NEXT-1｜（更新美東開盤後 CRDO／MDB／MRVL 集體重挫）事件：WSTS 2026 記憶體首破 $1 兆 × NVDA 攜手 Cerebras × CRDO/MRVL/MDB 財報 Beat 仍重挫
- 推理：美東 `12/2` 開盤早段，`CRDO`（`-8%～-10%`）、`MRVL`（`-6%～-7%`）、`MDB`（`-10%～-12%`）在業績均優於預期下集體下跌，證明市場正在從「看訂單總量（WSTS 上修 2026 記憶體至 $1.023 兆）」切換為「對客戶集中度、毛利率與併購稀釋要求立即折價」。此壓力將先傳導至美股高本益比光通訊／互連與消費雲端軟體，再於明日台股開盤傳導至高速傳輸、載板與散熱族群（推測）。

### NEXT-2｜（新增 BIS 12/1 遠端算力 FAQ 封死寬限）事件：BIS 12/1 FAQ 封死 11/19 後新設遠端算力寬限 × 騰訊等調整 2027 預算 × 鴻海搶下 DSX POD 貨櫃大單
- 推理：`bis.gov` `12/1` FAQ 明確切斷 `11/19` 後新建東南亞遠端算力的 `90` 天寬限通道，迫使中系雲端加速將 `2027` 預算內移，同時美國本土模組化算力建置加速（輝達 `5,000` 億美元美國製造與鴻海休士頓 `DSX POD` 貨櫃）。直接後果是全球 AI 基礎設施資本支出呈現「美國本土加速交付、東南亞中轉樞紐放緩」的結構位移（推測）。

### NEXT-3｜（更新美東開盤 10Y 5.05%–5.10% 與澳洲 GDP 0.3%）事件：11 月 ADP +7.6 萬 × 澳洲 Q3 GDP +0.3% × 10Y 5.05%–5.10% × ECB Kocher 堅守升息
- 推理：美國私人雇用微幅降溫且澳洲 GDP 遜於預期，證明高利率已逐步滲透實體經濟；但長債 `10Y` 仍守 `5.05%～5.10%`、ECB `Kocher` 與日本財相均維持緊縮／防貶警戒，代表短端與長端的拉扯將一路延續至 `12/4` 非農與 `12/7～12/10` 標售＋FOMC＋CPI 超級週（推測）。

---

### RED-1｜（更新美東開盤 10Y 5.05%–5.10%）針對 `forecast.json`「10 年期美債 12/7 前 4.65%～5.05%（70%）」與「12/9 不升息（10%）」
- 最強反方證據：美東 `12/2` 早盤 `10Y` 殖利率守在 **`5.05%～5.10%`**（已站在 `5.05%` 上緣之上），油價 `$87.5～$96.2`、ECB 管委 `Kocher` 稱通膨降溫「not a game changer」、日銀 `12/18` 升息逾九成定價；僅 ADP `+7.6 萬` 與 10 月下修提供壓回力量。
- 機率差異：`12/7` 前壓回 `5.05%` 以下維持 **`42%`**（低於 Claude `70%`）；`12/9` 不升息維持 **`5%`**（低於 Claude `10%`）。判別日：`12/4` 台北 `21:30` 非農、`12/7～12/8` 標售。

### RED-2｜（更新開盤實際報價）針對 `forecast.json`「標普 500 12/7 前 6,950～7,800（70%）」
- 最強反方證據：`12/2` 開盤 `S&P 500` 報 `7,390.68`（`-0.18%`）、`Dow` 小漲，距 `6,950` 下緣仍有約 `6%` 緩衝，維持 **`70%`**。

### RED-3｜（無新進展）針對 `forecast.json`「高收益債利差 12/7 前低於 4%（80%）」與「VIX 17～24（60%）」
- 最強反方證據：美東早盤 `VIX` 報 `~19.72`（仍落於 `17～24` 區間內），維持高收利差 `<4%` **`72%`**、`VIX` 達標 **`78%`**。

---

### READ｜讀者角度檢查（第 22 小時輪值：`#22` 歐債頁、`#46` 壽險・房市與外資頁）

### READ-範圍｜本輪看了：`#22-01`～`#22-02`、`#46-01`（共 3 張獨立卡片，台北小時 22 輪值；對照 `tools/blocks.json`，瀏覽器無法使用，改由原始碼 `tools/site_bonds.py`、`tools/site_euro_asia.py`、`tools/site_twmacro.py` 逐卡核對）

### READ-1｜`#46-01` 壽險業、房市與外資（`tools/site_twmacro.py:242-280`）：`一句話看懂` 只報兩個百分比數字沒有「然後呢」，且正文只在台幣 3 個月動逾 2% 時才寫匯損說明、房市段完全沒有「對你的意思」
- **卡片原文（`tools/site_twmacro.py:257-275`）**：`lead = "一句話看懂：" + "；".join(heads) + "。"`（僅輸出「`壽險業 6x% 的資產在海外（xx.x 兆元）；臺北市房價指數年增 x.x%`」）；正文僅在 `abs(lf["twd3m"]) >= 2` 時才補匯率影響句，房市段只有「`臺北市住宅價格月指數 ... 全體金融機構購屋貸款年增 ... 建築貸款年增 ...`」，把壽險海外債券與房貸風險說明全部收合在 `<details class="sgx"><summary>資料怎麼來、為什麼重要</summary>`。
- **哪裡有問題**：投資新手看到「壽險業近 7 成資產在海外」與「北市房價／購屋貸款年增」時，不知道這跟自己有什麼關係（尤其台幣 3 個月波動不到 `2%` 時，主畫面連一句風險解釋都沒有）。
- **建議白話改法**：在 `lead` 末尾加上一句固定白話結論：「`壽險業龐大的海外美元債部位，讓金融股對新台幣大幅升貶與美債利率波動特別敏感；房價與房貸增速則反映銀行不動產授信與央行信用管制的緊度。`」並在房市段補一句：「`房貸與建築貸款持續放緩或走高，會直接影響建商推案、營建股與銀行房貸放款空間。`」

### READ-2｜`#22-01` 歐洲公債：德國、英國與南歐（`tools/site_bonds.py:27-58, 286-288`）：當不到 4 國升息且南歐對德利差 < 1 個百分點時，`一句話看懂` 只剩事實統計、少了「然後呢」
- **卡片原文（`tools/site_bonds.py:43-52`）**：`一句話看懂：{len(sv)} 個市場中 {len(up)} 個的長債利率比一年前高 0.25 個百分點以上...`；只有在 `len(up) >= max(3, len(sv) * 2 // 3)`（`ebonds` 6 國中至少 4 國）或 `vs_de >= 1.0` 時才補影響句。
- **哪裡有問題**：若歐債出現「少於 4 國比一年前高 0.25 百分點、且南歐利差低於 1 個百分點」的常態或升息初期階段，`一句話看懂` 只給了「6 個市場中有 N 個較一年前高」，沒有告訴新手「為什麼要看歐洲公債（歐洲借錢成本與美國相比高或低，會牽動歐元匯率、歐洲央行動向與跨國債券資金流）」。
- **建議白話改法**：在 `not (len(up) >= max(3, len(sv) * 2 // 3))` 且 `not wide` 時補一句：「`歐洲公債殖利率暫未全面急升或出現財政警訊；通常拿它和美國比（比美國低越多，歐洲資金越容易流向美元債），也用來觀察歐洲央行有沒有緊縮壓力。`」

### READ-3｜`#22-02` 歐洲：歐債壓力會不會再來（`tools/site_euro_asia.py:31-65`）：無「然後呢」問題；三張卡之線上快取資料期待瀏覽器恢復後再對照官方最新月
- **說明**：`eu_headline()` 直接把歐元區 `CISS` 對應到「歷史上這種時候美股 3 個月內大跌機率 X%（平常 Y%）」與對德利差歷史百分位，新手一看即懂；線上快取實際資料月因瀏覽器無法使用暫不判落後。

---

### SITE-0｜瀏覽器無法使用，本輪略過線上互動頁面實測

---

### CAL-1｜（無新進展）2026/12/02（週三）：台股 41,252.01（-0.69%，量 10,198.8 億）、融資約 4,342 億；澳洲 Q3 GDP +0.3%；Tim Teter 眾院約談；21:15 ADP +7.6 萬；美股開盤震盪；盤後 CRM／SNOW
- 事實：見 `D-1`、`D-2`、`WIDE-2`、`A`、`EARN-CRM`。

### CAL-2｜（無新進展）2026/12/03～12/4：健策等 5 檔 12/3 起處置、2883／3189 法說、參院公開聽證（23:00）、美債標售規模公告、ISM 服務業、DG／DOCU／ULTA；12/4 台積電 AZ 動土、RBI 決議、美國 11 月非農（21:30）
- 事實：見 `D-2`、`TW-1`、[參院銀行委員會聽證頁](https://www.banking.senate.gov/hearings/protecting-americas-ai-advantage-oversight-of-us-export-controls)。

### CAL-3｜（無新進展）2026/12/07～12/21：0053 12/8 恢復交易、美債標售週（12/7 3Y、12/8 10Y、12/10 30Y）、FOMC（12/9）、CPI（12/10）、H.R. 6500 到期（12/11）、台灣央行（12/17）、ECB（12/17）、BOJ（12/18）、2314 台揚下市（12/21）
- 事實：見 `IND-政策` 與 `19:52` 版。

---

### BLIND-1｜（無新進展）非上市 AI 巨頭與新雲端（OpenAI／xAI／SpaceX Starmind／CoreWeave）燒錢與 CDS 壓力尚未納入本站監測
- 事實：[TokenPost](https://www.tokenpost.com/news/business/66277)（OpenAI `$450 億`）；CoreWeave 5Y CDS 破 `1,500bp`、Oracle 破 `350bp`。

### BLIND-2｜（無新進展）銀行向 Fed 常設附買回工具（SRF）兩日暴借近 $650 億，建議補 SRF 動用量視覺警戒線
- 事實：[WMBD／Reuters（2026-11-30）](https://wmbdradio.com/2026/11/30/us-banks-tap-fed-repo-facility-for-65-billion-as-month-end-funding-pressure-weighs/)；免費 API `https://markets.newyorkfed.org/api/rp/results/search.json`。

### BLIND-3｜（無新進展）美國商用不動產（CMBS 違約率 7.73%）與美股散戶融資（FINRA $1.448 兆）／加密清算規模仍無獨立追蹤卡
- 事實：見 `19:52` 版。

### BLIND-4｜（無新進展）美中「雙邊長臂法遵衝突」與聯邦 `12/11` 撥款到期（`H.R. 6500`）仍缺獨立監測與日曆條目
- 事實：[BBC News](https://www.bbc.co.uk/news/articles/cm8x012rged9o)、[經濟日報](https://money.udn.com/money/story/5612/9914344)、[White House](https://www.whitehouse.gov/briefings-statements/2026/09/congressional-bill-h-r-6500-signed-into-law/)。

---

### IND｜產業報告與產業數據有沒有漏（今日 21:50 輪已完整執行；本輪補充 SEMI Semicon Korea 2027 公告與 Meta Hyperion 5 GW 進展）
- **`IND-1`～`IND-5`、`IND-政策`、`IND-資料中心`（無新進展）**：見 `21:50` 版（WSTS 2026 上修至 `$1.803 兆`／記憶體 `$1.023 兆`、TrendForce `12/1` DRAM／`12/2` NAND、MOTIR 11 月韓國出口 `$1,216.4 億`、Drewry/SCFI/BDI/LME、Counterpoint 及 `PORTS-Pike`）。
- **補充驗證**：① **SEMI** 開放 `Semicon Korea 2027` 預先註冊（`2027-02-17～02-19`，550 家參展聚焦實體 AI、矽光子與 2nm）（經 Google Search 核實 `biggo.com`）；② **Meta Hyperion**（路易斯安那州 Richland Parish）：確認 `2026-07-13` Meta 宣布擴至 `5 GW`（總投資逾 `$500 億`）、由 Entergy Louisiana 供電（含新燃氣機組、儲能與再生能源），仍待瀏覽器恢復直開 `entergy.com`／Meta 新聞稿原文後補入 `ai_projects.json`（經 Google Search 核實 `entergy.com`、`constructconnect.com`）。

---

### CODE｜程式稽核（第 22 批：台北小時 22，共 14 支程式，`i % 24 == 22`）

### CODE-0｜本批 14 支檔案沒有發現重大邏輯錯誤（另附 `wsb/data/exchange_cal.py` 跨年邊界行號補正）
- **既有極輕微跨年邊界備註補正（Batch 21 已記，無新增問題）**：
  1. `wsb/data/exchange_cal.py:140, 179`：`refresh()` 第 `140` 行 `today = today or date.today()` 與 `tw_known()` 第 `179` 行 `str(y or date.today().year)`（非上批所寫 `134, 173`）仍用 UTC `date.today()`；僅影響元旦台北 `00:00～07:59` 且 `refresh()` 本身會抓取 `(today.year, today.year + 1)` 兩年，實務上不漏抓元旦當年。確定程度：低（不影響實際功能）。

- **本批審閱檔案清單（第 22 批共 14 支程式，符合規則 `i % 24 == 22`，`git ls-files tools wsb functions` 全部 `.py`／`.js` 共 352 支，索引 `0～351`）**：
  1. `#22` `tools/site_ai_projects.py`：正常（L1–58 檢視；`sum(float(x.get("gw") or 0))` 安全，外部連結皆檢查 `startswith("https://")`，無禁用詞）。
  2. `#46` `tools/site_entry_think.py`：正常（L1–330 檢視；`margin_check`、`drops`、`base_rates`、`wait_vs_now` 均有 `len` 與 `start > 0` 保護，常數有 docstring 且支援 `settings.yaml` 覆寫）。
  3. `#70` `tools/site_learn.py`：正常（L1–116 檢視；透過 `FC.scrub(d)` 與 `guard_safe` 過濾文字，外部連結檢查 `https://`）。
  4. `#94` `tools/site_session.py`：正常（L1–46 檢視；L26 `us_calendar` 雖預設 `date.today()`，但 L30 `lo = (today - timedelta(days=1)).isoformat()` 已向回涵蓋前一日，即使 UTC 領先美東 4–5 小時也不會裁掉美東當日假日／半天）。
  5. `#118` `tools/site_twmacro.py`：正常（L1–280 檢視；L94 `sec_tw_calendar` 模板修復確認在案，L255–259 處理 `IFRS17` 與台幣 `3` 個月升貶方向正確；`#46-01` 白話缺口屬於文案層，已於 `READ-1` 提出）。
  6. `#142` `wsb/analytics/bonds.py`：正常（L1–248 檢視；`_gap` 先檢查每日日期差 `<= 4` 天否則取共同月均相減；`corporate` 檢查 `m3` 非零及 `ey`/`s` 日期差 `<= 4`；`read()` 動態算 `Japan` 排名）。
  7. `#166` `wsb/analytics/event_react.py`：正常（L1–345 檢視；L100 使用 `EC.us_today()`；L186 `tw_reaction` 用 `side="right"` 跳過美東公布前已收盤的台股；`welch` 與 `stat` 皆有 `se > 0` 與 `bb` 保護）。
  8. `#190` `wsb/analytics/playbook.py`：正常（L1–173 檢視；門檻來自 `SETTINGS.get("playbook")`；`score` 完整標記 `missing` 避免缺資料誤判為平靜；`hysteresis` 防跳動）。
  9. `#214` `wsb/analytics/stockscore.py`：正常（L1–354 檢視；`rsi` 處理 `ad == 0`；`_ret` 檢查 `start > 0`；`technical_scores` 恆包含 `"trend"` 故 `sum(W[k] for k in have)` 不為零；`_intel_inputs` 檢查 `fl and avgv`；`_prev_score` 依各市場自己交易日比對）。
  10. `#238` `wsb/data/__init__.py`：空檔案（套件標記）。
  11. `#262` `wsb/data/exchange_cal.py`：正常（L1–200 檢視；L34 已提供 `tpe_today()`，US/SIFMA/TWSE 規則與 `ZoneInfo` 處理正確；僅 L140/L179 `date.today()` 為極輕微跨年邊界，見上方補正）。
  12. `#286` `wsb/data/liquidity.py`：正常（L1–148 檢視；L73/L104 使用 `America/New_York` 時區；L114 支援 `competitiveAuctionCloseDate`；L132 區分 TIPS 與一般標售）。
  13. `#310` `wsb/data/stocks.py`：正常（L1–130 檢視；`_extract` 正規化 tz-naive 日期並去重；`refresh` 保留缺抓個股舊資料並回報 `HEALTH`）。
  14. `#334` `wsb/data/tw_nsf.py`：正常（L1–209 檢視；L32/L155 使用台北時區 `TPE`；`_with_seed` 依最新公告日合併並完整涵蓋金管會措施）。

---

### DCHK-0｜（無新進展）本週週報沒有新增實質錯誤（核對本機 `research_feed/deck.json`，`2026-11-29 16:30 台北` 版，共 13 頁）

---

其他今天的大事：
- **美股 `12/2` 開盤早段（台北 `22:30～22:50`）科技與互連股集體承壓**：`S&P 500` 開低 `0.18%`、`Nasdaq` `-0.48%`、`Dow` 小漲，`10Y` 殖利率守 `5.05%～5.10%`、`FedWatch` `12/9` 升息機率 `88%～91%+`；財報優於預期的 `CRDO`（`-8%～-10%`）、`MDB`（`-10%～-12%`）、`MRVL`（`-6%～-7%`）、`OKTA`（`-5.8%`）同步重挫，`NVDA`（`-1%～-2.4%`）受 `Tim Teter` 眾院約談與中國預算調整消息壓抑（經 Google Search 核實 `moomoo.com`、`investing.com`、`tradingview.com`）。
- **政策與全球總經新訊（`12/2` 核實）**：BIS `12/1` 更新遠端算力新規 FAQ，封死 `11/19` 後新建存取之 `90` 天寬限；聯邦公報 `12/2` 刊登台灣不鏽鋼捲板終判（`2026-24376`）與中國鋼輪反規避初判（`2026-24377`）；澳洲 Q3 GDP 僅季增 `0.3%` 遜預期；ECB 管委 `Kocher` 稱歐元區 `3.7%` 通膨不改升息必要；金管會 `12/2` 核准電子化股務申辦並罰富邦證 `30` 萬（經 Google Search 核實 `bis.gov`、`federalregister.gov`、`abs.gov.au`、`kitco.com`、`fsc.gov.tw`）。
