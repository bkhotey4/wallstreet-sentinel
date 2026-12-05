"""12-05: late-filing notices (NT 10-Q / NT 10-K) of watched companies become SEC alerts.  Run: python -m tests.test_sec_nt"""
from wsb.data import sec_officers as S

XML = """<feed><entry><title>NT 10-Q - NVIDIA CORP (0001045810) (Filer)</title>
<link rel="alternate" type="text/html" href="https://www.sec.gov/Archives/edgar/data/1045810/000104581026000095/0001045810-26-000095-index.htm"/>
<updated>2026-12-04T16:45:13-05:00</updated><id>urn:tag:sec.gov,2008:accession-number=0001045810-26-000095</id></entry>
<entry><title>NT-NCEN - Alpha Alternative Assets Fund (0001777529) (Filer)</title>
<link rel="alternate" type="text/html" href="https://www.sec.gov/x-index.htm"/>
<updated>2026-12-03T16:53:18-05:00</updated><id>urn:tag:sec.gov,2008:accession-number=0001398344-26-021194</id></entry>
<entry><title>NT 10-K/A - SOME CO (0000000001) (Filer)</title>
<link rel="alternate" type="text/html" href="https://www.sec.gov/y-index.htm"/>
<updated>2026-12-03T16:53:18-05:00</updated><id>urn:tag:sec.gov,2008:accession-number=0000000001-26-000001</id></entry></feed>"""

NARR = ("PART III - NARRATIVE ... the Board commenced an independent investigation ... NVIDIA identified material weaknesses "
        "in its internal control ... should no longer be relied upon ... violations of export control rules.")


def main() -> None:
    rows = S.parse_nt(XML)
    assert [(r["cik"], r["form"], r["acc"]) for r in rows] == [("1045810", "NT 10-Q", "0001045810-26-000095")], rows
    fl = S.nt_flags(NARR)
    assert fl == ["重大內控缺失", "調查中", "先前結論不可再信賴", "出口管制"], fl
    k = {"flags": fl}
    t = S.title_of("NVDA", "輝達", k, "NT 10-Q")
    assert t.startswith("SEC 申報：輝達（NVDA）來不及在期限內交季報") and "重大內控缺失" in t, t
    assert S.severity({"item": "NT 10-Q", "flags": fl, "t": t}) == 4
    assert S.severity({"item": "NT 10-K", "flags": [], "t": ""}) == 3
    pub = S.public({"ts": 1, "alerts": [{"acc": "a", "ts": 1, "sym": "NVDA", "zh": "輝達", "url": "u", "item": "NT 10-Q", "t": t, "flags": fl}]})
    assert pub["items"][0]["tags"] == ["美股", "延遲申報"] and pub["items"][0]["sev"] == 4, pub
    print("test_sec_nt ok")


if __name__ == "__main__":
    main()
