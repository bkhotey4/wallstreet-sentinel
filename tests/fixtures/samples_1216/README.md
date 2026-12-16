# Raw samples fetched from the home PC, 2026-12-16 (Taipei ~08:30)

User-Agent: `Mozilla/5.0 (WallStreet Sentinel research site)`, python requests. Status | seconds | bytes.

## HKEX Stock Connect (southbound)
- `https://www.hkex.com.hk/eng/csm/DailyStat/data_tab_daily_{YYYYMMDD}e.js` — 200, 0.1–0.3 s, ~8.6 KB. Dates 20261215, 20261214, 20261211 OK; 20261212 (Saturday) 404.
  Body is `tabData = [...]` (JS, JSON-like). 4 blocks: SSE Northbound, SSE Southbound, SZSE Northbound, SZSE Southbound.
  Southbound schema: Total Turnover, Buy Turnover, Sell Turnover, Total Trade Count, Buy Trade Count, Sell Trade Count, ETF Turnover (HKD mn) + top-10 table.
  Net southbound buying = Buy − Sell, SSE + SZSE southbound.
- No multi-day history file found. Historical-Daily page (200, 2.2 s) is a shell that loads `/csmMarketStatistics.js` and the same per-date files; history = loop the dated file backwards.

## JPX trading by investor type
- index page 200, 0.38 s. Weekly files: `stock_1_w_YYYYMMDD_YYYYMMDD.xlsx` (+pdf). Latest = week 2026-11-30 → 12-04 (`vk0khi000002xsoo-att/…`). Links are opaque ids → scrape index.html for them.
- Weekly xlsx: 1 sheet "投資部門別 株式売買状況 Stocks by Investor", rows per market (TSE Prime …), Shares and Value (thousand shares / thousand yen), columns Sales / Purchases / Balance per investor type (Proprietary, Individuals, Foreigners, Securities Cos., Institutions, Investment Trusts …).
- Monthly page `00-01.html`, annual page `00-02.html` (200). Annual value file `stock_val_1_y25.xls` (200, 89.6 KB) included. A monthly xls link (m2608) answered 404.

## BOJ MPM schedule
- `https://www.boj.or.jp/en/mopo/mpmsche_minu/index.htm` 200, 0.23 s. Tables `#p2026`, `#p2027`.
  2026 remaining: **Dec 17–18** (Summary of Opinions Dec 28; minutes Jan 27 2027).
  2027: Jan 21–22, Mar 17–18, Apr 27–28, Jun 10–11, Jul 21–22, Sep 21–22, Oct 28–29, Dec 16–17.

## FINRA short interest
- API GET `…/consolidatedShortInterest?limit=5` 200, 1.05 s — no login, but returns the OLDEST rows (2020-04-15) and cannot sort.
- API POST with `compareFilters` symbol only: 200, 1.3 s, 2020 rows. Sorting gives 400 ("allowed only if partition key settlementDate is in an EQUAL compareFilter").
- **Working API route:** POST `compareFilters:[{compareType:"EQUAL",fieldName:"settlementDate",fieldValue:"2026-11-30"}]` + `domainFilters:[{fieldName:"symbolCode",values:[…]}]` → 200, 0.4 s (`finra_api_6syms_2026-11-30.json`). 2026-11-28 and 2026-12-15 → 204 (no data).
- CDN files: `https://cdn.finra.org/equity/otcmarket/biweekly/shrt{YYYYMMDD}.csv` → 200 for 20261130 and 20261113 (~2.7 MB, ~22.5k rows, pipe-delimited, quoted). `.txt` → 403; other dates 403 (non-existing date also gives 403, not 404).
- Latest settlement date: **2026-11-30** (previous 2026-11-13). Next expected ~12-15 (published ~8 business days later).
- Fields: accountingYearMonthNumber, symbolCode, issueName, issuerServicesGroupExchangeCode, marketClassCode, currentShortPositionQuantity, previousShortPositionQuantity, stockSplitFlag, averageDailyVolumeQuantity, daysToCoverQuantity, revisionFlag, changePercent, changePreviousNumber, settlementDate.
- `finra_shrt*_trim.csv` = header + first 999 rows + the 6 symbols (NVDA TSLA AAPL GME SMCI MSTR) for both periods.
- Note: daysToCoverQuantity floors at 1.00 (NVDA 333.7 M / 397.3 M ADV = 0.84 shown as 1.00); OTC rows with zero ADV show 999.99. Compute days-to-cover yourself.
- Short % of float is NOT in FINRA data; needs shares outstanding from SEC (dei:EntityCommonStockSharesOutstanding).

## Congress roll calls
- House index `https://clerk.house.gov/evs/2026/index.asp` → **404** (old index gone). `https://clerk.house.gov/Votes` 200 (search page, included).
- Roll XML `https://clerk.house.gov/evs/2026/roll{NNN}.xml` works (200, 0.3 s). Missing roll = 200 with a 65-byte `<xml>Error sanitizing file …</xml>` body → test size/content, not status.
  Newest 2026 roll = **362** (15-Dec-2026, H RES 1696, failed). `house_roll351.xml`, `house_roll362.xml` included.
- Senate `https://www.senate.gov/legislative/LIS/roll_call_lists/vote_menu_119_2.xml` → **403** from this PC with the site's User-Agent (0.8 s). Not retried with a disguised browser UA. Senate needs another route (e.g. congress.gov API with a key, or the cloud side).

## Yahoo
- chart JSON `JPY=X` 200 (0.67 s), `^N225` 200 (0.70 s). Status only, not saved.

(12-16 cloud thread: the pages and API samples the tests do not use were removed to keep the repo small; the notes above still describe them.)
