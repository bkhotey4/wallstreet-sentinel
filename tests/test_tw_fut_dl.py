"""三大法人期貨: take TAIFEX's own download when the OpenAPI is still a day behind (11-25 22:26 it served 11/24)."""
from wsb.data import taiwan as TW

CSV = ("日期,商品名稱,身份別,多方交易口數,多方交易契約金額(千元),空方交易口數,空方交易契約金額(千元),多空交易口數淨額,多空交易契約金額淨額(千元),"
       "多方未平倉口數,多方未平倉契約金額(千元),空方未平倉口數,空方未平倉契約金額(千元),多空未平倉口數淨額,多空未平倉契約金額淨額(千元)\r\n"
       "2026/11/27,臺股期貨,自營商,2896,22801210,4043,31838441,-1147,-9037231,2076,16350709,5642,44424236,-3566,-28073527\r\n"
       "2026/11/27,臺股期貨,投信,159,1251868,724,5700107,-565,-4448239,107671,847370770,3316,26096920,104355,821273850\r\n"
       "2026/11/27,臺股期貨,外資及陸資,53803,423466852,53882,424021057,-79,-554205,7862,61909941,115365,907979790,-107503,-846069849\r\n")


def _api(d):
    return [{"Date": d, "ContractCode": "臺股期貨", "Item": w, "OpenInterest(Net)": "1", "TradingVolume(Net)": "1"}
            for w in ("自營商", "投信", "外資及陸資")]


def test_parse():
    rows = TW.parse_fut_dl(CSV)
    assert len(rows) == 3 and rows[2]["Date"] == "20261127" and rows[2]["Item"] == "外資及陸資"
    assert rows[2]["OpenInterest(Net)"] == "-107503" and rows[2]["TradingVolume(Net)"] == "-79"
    assert TW.parse_fut_dl("") == [] and TW.parse_fut_dl("<html>查無資料</html>") == []
    assert TW.parse_fut_dl(CSV.splitlines()[0]) == []                 # header only (before 15:00)


def test_newer():
    dl = TW.parse_fut_dl(CSV)
    assert TW.newer_inst(_api("20261126"), dl) is dl                  # API a day behind → download
    api = _api("20261127")
    assert TW.newer_inst(api, dl) is api                              # same day → keep the API
    assert TW.newer_inst(None, dl) is dl                              # API failed
    assert TW.newer_inst(_api("20261126"), dl[:2]) is not dl          # incomplete download → not used
    assert TW.newer_inst(None, []) is None


if __name__ == "__main__":
    test_parse(); test_newer()
    print("ok")
