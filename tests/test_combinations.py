"""Every structure the card format allows must serialise to valid TEI.

The fixture shows what real cards look like; this shows that nothing the
model is *permitted* to return can break the file. It builds synthetic cards
covering:

  * every region role, each holding every segment type, plain and in every style
  * every segment type holding every part type (with styles and uncertainty)
  * those same combinations in the main entry and body, so the derived
    description (biblStruct and msDesc) sees them too
  * every card function and item type
  * awkward text: line breaks with indents, {?}/{illegible}, long space runs,
    & < > " characters; names without keys, dates without values,
    non-numeric quantities

and validates the result against tei_all, reporting each distinct failure
with the combination that caused it.

    python tests/test_combinations.py
"""
from __future__ import annotations

import collections
import sys
from pathlib import Path

from lxml import etree

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))

from bergcat.schema import (CARD_FUNCTIONS, ITEM_TYPES, NOTE_SUBTYPES, PLACES,  # noqa: E402
                            REGION_ROLES, SEGMENT_TYPES, STYLES)
from test_encode import build  # noqa: E402

ATTRS = {
    "persName": {"key": "Howe, W. T. H.", "role": "author"},
    "orgName": {"key": "Macmillan & Co.", "role": "publisher"},
    "placeName": {"key": "London"},
    "date": {"from": "1932", "to": "1933"},
    "title": {"level": "a"},
    "extent": {"quantity": "2", "unit": "v."},
    "dimensions": {"quantity": "17½", "unit": "cm"},       # non-numeric quantity
    "editionSize": {"quantity": "150"},
    "docType": {"expan": "Autograph letter signed"},
    "abbr": {"expan": "edition"},
    "copyNumber": {"n": "1"},
    "ref": {"role": "see", "target": "Kipling, Rudyard"},
    "num": {"quantity": "6"},
}
TEXT = {"text": "plain & <odd> \"text\"", "persName": "W. T.\n   H. Howe", "date": "1932-33",
        "title": "A title{?}", "extent": "2 v.", "dimensions": "17½cm.",
        "holdingsCode": "H.", "copyNumber": "1.", "citedRange": "p.179-180"}


def seg(t, parts=(), style=(), extra=None, text=None):
    a = dict(ATTRS.get(t, {}))
    a.update(extra or {})
    parts = list(parts)
    txt = "".join(p["text"] for p in parts) if parts else (text or TEXT.get(t, f"{t} text   here"))
    s = {"text": txt, "type": t, "style": list(style),
         "attrs": [{"k": k, "v": v} for k, v in a.items()]}
    s["parts"] = parts
    return s


def part(t, style=(), extra=None):
    p = seg(t, style=style, extra=extra)
    del p["parts"]
    return p


def region(role, segs, subtype="none", place="inline", indent=0, same_line=False):
    return {"role": role, "subtype": subtype, "place": place, "indent": indent,
            "same_line": same_line, "segments": segs}


def card(regions, function="bibliographic", item="printed_book"):
    return {"is_blank": False, "confidence": "medium", "card_function": function,
            "item_type": item, "card_number": 0, "continues": False,
            "regions": regions, "notes": ["a note & <one>"]}


def every_segment():
    """Each type plain, in each style, uncertain, and with odd/missing attrs."""
    out = []
    for t in SEGMENT_TYPES:
        out.append(seg(t))
        out += [seg(t, style=[st]) for st in STYLES]
        out.append(seg(t, style=["underline", "strikethrough", "handwritten"]))
        out.append(seg(t, extra={"cert": "low", "reason": "ink & bleed"}))
        out.append(seg(t, extra={"key": "", "role": "", "when": "", "quantity": "x", "n": "a"}))
        out.append(seg("text", text="\n" + " " * 4 + "{illegible}" + " " * 5 + "end\n"))
    return out


def every_nesting():
    """Each segment type holding each part type (plain, styled, uncertain)."""
    out = []
    for outer in SEGMENT_TYPES:
        for inner in SEGMENT_TYPES:
            ps = [part("text"), part(inner), part(inner, style=["underline"]),
                  part(inner, extra={"cert": "medium"}), part("text")]
            out.append(seg(outer, parts=ps))
    return out


def main() -> int:
    cards = {}
    segs, nests = every_segment(), every_nesting()
    for i, role in enumerate(REGION_ROLES):
        sub = NOTE_SUBTYPES[i % len(NOTE_SUBTYPES)] if role == "note" else "none"
        cards[f"seg-{role}"] = card([region(role, segs, subtype=sub,
                                            place=PLACES[i % len(PLACES)], indent=i % 5,
                                            same_line=bool(i % 2))])
    for i, role in enumerate(REGION_ROLES):
        cards[f"nest-{role}"] = card([region(role, nests)])
    # descriptions: the same material where describe() looks for it
    for item in ITEM_TYPES:
        for function in CARD_FUNCTIONS:
            regs = [region("main_entry", segs[:40] + nests[:60]),
                    region("body", nests),
                    *[region("note", segs[:30], subtype=s) for s in NOTE_SUBTYPES],
                    region("copies", [seg("text", text="Two copies:\n"), seg("copyNumber"),
                                      *nests[:30], seg("copyNumber"), seg("holdingsCode")]),
                    region("holdings", [seg("holdingsCode"), seg("text", text=" "),
                                        seg("holdingsCode", style=["underline"])])]
            cards[f"desc-{item}-{function}"] = card(regs, function=function, item=item)
    cards["empty"] = card([])
    cards["blank"] = {**card([]), "is_blank": True}

    xml = build(cards)
    out = ROOT / "data" / "out" / "combinations.xml"
    out.write_text(xml, encoding="utf-8")
    doc = etree.fromstring(xml.encode("utf-8"), etree.XMLParser(huge_tree=True))
    rng = etree.RelaxNG(etree.parse(str(ROOT / "schema" / "tei_all.rng")))
    n_cards = len(cards)
    if rng.validate(doc):
        print(f"OK: {n_cards} synthetic cards ({len(xml) / 1e6:.1f} MB) valid against tei_all")
        return 0
    lines = xml.split("\n")
    seen = collections.OrderedDict()
    for e in rng.error_log:
        if e.message not in seen:
            seen[e.message] = (e.line, lines[e.line - 1].strip()[:220] if e.line else "")
    print(f"FAIL: {len(rng.error_log)} errors, {len(seen)} distinct")
    for msg, (line, src) in seen.items():
        print(f"- {msg}\n    line {line}: {src}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
