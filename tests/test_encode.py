"""End-to-end check of the card format -> TEI encoder, without the API.

    python tests/make_fixture.py
    python tests/test_encode.py            # exits non-zero on any failure

1. every fixture card satisfies CARD_SCHEMA (the API's strict contract) and
   check_card (the encoder's own contract);
2. the TEI built from them is valid against tei_all (schema/tei_all.rng);
3. the encoding is lossless: reading each card's transcription back out of the
   TEI (lb -> newline, space -> spaces, gap -> marker) gives exactly the text
   the model returned;
4. nothing tagged is dropped: every name, date, title, ref and imprint in the
   input is an element in the output.
"""
from __future__ import annotations

import collections
import json
import sys
from pathlib import Path

from lxml import etree

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from bergcat.encode import Authority  # noqa: E402
from bergcat.schema import CARD_SCHEMA, check_card  # noqa: E402
from bergcat.tei import _document, vlm_card_to_tei  # noqa: E402
from bergcat.validate import read_back  # noqa: E402

TEI = "{http://www.tei-c.org/ns/1.0}"
NS = {"t": "http://www.tei-c.org/ns/1.0"}
failures: list[str] = []


def fail(msg: str) -> None:
    failures.append(msg)
    print("  FAIL", msg)


def build(cards: dict) -> str:
    auth = Authority()
    divs, zones = [], []
    for k, (cid, data) in enumerate(cards.items()):
        zid = f"zone-{cid}"
        zones.append(f'      <zone xml:id="{zid}" ulx="0" uly="0" lrx="10" lry="10">'
                     f'<graphic url="images/{cid}.png"/></zone>')
        divs.append(vlm_card_to_tei(data, cid, zid, 0, 0, auth, seq=k + 1))
    page = ('      <div type="page" xml:id="fixture-p1" n="1">\n'
            '        <pb n="1" facs="#surface-fixture"/>\n' + "\n".join(divs) + "\n      </div>")
    facs = ('    <surface xml:id="surface-fixture" ulx="0" uly="0" lrx="10" lry="10">\n'
            + "\n".join(zones) + "\n    </surface>")
    return _document("fixture", "fixture", [facs], [page], auth.to_xml("  "))


def main() -> int:
    fixture = json.loads((ROOT / "tests" / "fixture_cards.json").read_text(encoding="utf-8"))
    cards = fixture["results"]

    print("1. contract")
    try:
        import jsonschema
        v = jsonschema.Draft202012Validator(CARD_SCHEMA)
        for cid, c in cards.items():
            for e in v.iter_errors(c):
                fail(f"{cid}: schema: {e.message} at {list(e.path)}")
    except ImportError:
        print("  (jsonschema not installed; skipped the API-schema check)")
    for cid, c in cards.items():
        for p in check_card(c):
            fail(f"{cid}: {p}")

    print("2. TEI validity")
    xml = build(cards)
    out = ROOT / "data" / "out" / "fixture.xml"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(xml, encoding="utf-8")
    doc = etree.fromstring(xml.encode("utf-8"))
    rng = etree.RelaxNG(etree.parse(str(ROOT / "schema" / "tei_all.rng")))
    if not rng.validate(doc):
        for e in rng.error_log:
            fail(f"tei_all line {e.line}: {e.message}")

    print("3. lossless")
    for cid, c in cards.items():
        card_el = next(d for d in doc.iter(TEI + "div")
                       if d.get("{http://www.w3.org/XML/1998/namespace}id") == cid)
        regions = card_el.find("t:div[@type='transcription']", NS)
        got = [read_back(r) for r in regions]
        # Region edges: the file lays each region out on its own lines, so
        # spacing at a region's very start or end is layout, not content.
        want = ["".join(s["text"] for s in r["segments"]).strip() for r in c["regions"]]
        # typewriter spacing: runs of 1-2 spaces are kept as text, 3+ as <space/>
        for i, (g, w) in enumerate(zip(got, want)):
            if g != w:
                fail(f"{cid} region {i}: read back {g!r}\n         expected {w!r}")
        if len(got) != len(want):
            fail(f"{cid}: {len(got)} regions out, {len(want)} in")

    print("4. nothing dropped")
    want = collections.Counter()
    for c in cards.values():
        for r in c["regions"]:
            for s in r["segments"]:
                for x in [s, *s.get("parts", [])]:
                    want[x["type"]] += 1
    body = doc.find(".//t:text", NS)
    trans = [d for d in body.iter(TEI + "div") if d.get("type") == "transcription"]
    got = collections.Counter()
    for t in trans:
        for e in t.iter():
            got[etree.QName(e).localname] += 1
    pairs = {"persName": "persName", "orgName": "orgName", "placeName": "placeName",
             "date": "date", "title": "title", "ref": "ref", "imprint": "bibl",
             "docType": "term", "holdingsCode": "abbr"}
    for k, el in pairs.items():
        if k == "imprint":
            n_bibl = sum(1 for t in trans for e in t.iter(TEI + "bibl") if e.get("type") == "imprint")
            if n_bibl != want[k]:
                fail(f"imprint: {want[k]} in, {n_bibl} out")
            continue
        if got[el] < want[k]:
            fail(f"{k}: {want[k]} in, {got[el]} <{el}> out")
    auth = doc.find(".//t:standOff", NS)
    n_auth = 0 if auth is None else sum(1 for e in auth.iter() if etree.QName(e).localname in ("person", "org", "place"))
    print(f"  {sum(want[k] for k in ('persName','orgName','placeName'))} names -> {n_auth} authority entries")
    for k in sorted(pairs):
        print(f"  {k:13} {want[k]:3} in")

    print(f"\n{'OK' if not failures else str(len(failures)) + ' failures'}  ->  {out}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
