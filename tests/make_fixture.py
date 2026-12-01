"""Hand-encoded model results for six real cards, in the `schema.py` format.

Read from the card images (data/cards/...), one card per function below. They
are the test fixture for the encoder: every structure the cards show is here —
tracing, filing heading, run-in title after a bracketed attribution, imprint
with printer and place, series, issue note, citation of a bibliography,
numbered copies with holdings codes, underlined With: and Inserted links,
letters with recipient, place and date range, uncertain digits.

    python tests/make_fixture.py   -> tests/fixture_cards.json
"""
import json
from pathlib import Path


def S(type_, body, style=(), **attrs):
    """A segment. `body` is its text, or a list of parts whose texts join to it."""
    parts = body if isinstance(body, list) else []
    text = "".join(p["text"] for p in parts) if parts else body
    seg = {"text": text, "type": type_, "style": list(style),
           "attrs": [{"k": k, "v": str(v)} for k, v in attrs.items()]}
    seg["parts"] = parts
    return seg


def P(type_, text, style=(), **attrs):
    """A part (no further nesting)."""
    return {"text": text, "type": type_, "style": list(style),
            "attrs": [{"k": k, "v": str(v)} for k, v in attrs.items()]}


def T(text, style=()):
    return S("text", text, style)


def R(role, segs, subtype="none", place="inline", indent=0, same_line=False):
    return {"role": role, "subtype": subtype, "place": place, "indent": indent,
            "same_line": same_line, "segments": segs}


def card(regions, function="bibliographic", item="printed_book", notes=(),
         confidence="high", card_number=0, continues=False):
    return {"is_blank": False, "confidence": confidence, "card_function": function,
            "item_type": item, "card_number": card_number, "continues": continues,
            "regions": regions, "notes": list(notes)}


wise_byron = card([
    R("tracing", [T("BB\n("), S("persName", "Byron", key="Byron", role="subject"), T(")")],
      place="top_right"),
    R("main_entry", [S("persName", "Wise, Thomas James", key="Wise, Thomas James", role="author"),
                     T(".")]),
    R("body", [
        S("title", [P("text", "A bibliography of the writings of "),
                    P("persName", "George\nGordon Noel, baron Byron",
                      key="Byron, George Gordon Noel, baron", role="subject")], level="m"),
        T(".  "),
        S("imprint", [P("pubPlace", "London"), P("text", ": "),
                      P("publisher", "Printed for\nprivate circulation only"),
                      P("text", " [by the "),
                      P("orgName", "Dunedin press", key="Dunedin Press", role="printer"),
                      P("text", ",\n"), P("placeName", "Edinburgh", key="Edinburgh"),
                      P("text", "]  "), P("date", "1932-33", **{"from": 1932, "to": 1933}),
                      P("text", ".")]),
        T("  "), S("extent", "2 v.", quantity=2, unit="v."),
        T("  "), S("dimensions", "26cm.", quantity=26, unit="cm"),
        T("  "), S("edition", "1st ed."),
    ], indent=2),
    R("note", [S("editionSize", [P("text", "1", ), P("num", "8", cert="medium",
                                                     reason="ink bleed; could be 5"),
                                 P("text", "0 copies printed.")], quantity=180)],
      subtype="edition"),
    R("copies", [T("Two copies:\n"), S("copyNumber", "1.", n=1),
                 T("  Presentation copy, inscribed, from the author\nto "),
                 S("persName", "W. T. H. Howe", key="Howe, W. T. H.", role="recipient"),
                 T(".\n"), S("copyNumber", "2.", n=2), T("  "), S("holdingsCode", "H.")]),
])

winters = card([
    R("tracing", [T("m.b.\n("), S("persName", "Symons, J.", key="Symons, J.", role="recipient"),
                  T(")")], place="top_right"),
    R("main_entry", [S("persName", "Winters, Yvor", key="Winters, Yvor", role="author")]),
    R("body", [
        S("docType", "T. L. S.", expan="Typed letter signed"), T(" to "),
        S("persName", "Julian Symons", key="Symons, Julian", role="recipient"), T(".\n"),
        S("placeName", "Box 155, Los Altos, Calif.", key="Los Altos, Calif."), T(",\n"),
        S("date", "Nov. 15, 1938", when="1938-11-15"), T(".  "),
        S("extent", "1 p.", quantity=1, unit="p."),
    ], indent=3),
    R("note", [
        T("With "), S("docType", "T. L.", expan="Typed letter"), T(" (carbon) reply dated "),
        S("date", "Dec. 21, 1938", when="1938-12-21"), T(".\n"),
        S("extent", "1 p.", quantity=1, unit="p."),
    ], subtype="accompanying_material"),
], item="letter")

browning = card([
    R("filing_heading", [S("persName", "WISE, T. J.", key="Wise, T. J.", role="subject"),
                         T(" - Forgeries")], place="top_left"),
    R("main_entry", [S("persName", "Browning, Robert", key="Browning, Robert", role="author")]),
    R("body", [
        S("title", "The statue and the bust", level="m"), T(".  "),
        S("imprint", [P("pubPlace", "London"), P("text", ": "),
                      P("publisher", "E. Moxon"), P("text", ",\n"),
                      P("date", "1855", when=1855), P("text", ".")]),
        T("  "), S("dimensions", "17½cm.", quantity=17.5, unit="cm"),
    ], indent=3),
    R("note", [
        T("See: "),
        S("citation", [P("persName", "Carter", key="Carter", role="author"), P("text", " and "),
                       P("persName", "Pollard", key="Pollard", role="author"), P("text", ".  "),
                       P("title", "An enquiry", level="m"), P("text", ".  "),
                       P("pubPlace", "London"), P("text", ",\n"),
                       P("date", "1934", when=1934, cert="medium", reason="last digit blotted"),
                       P("text", ", "), P("citedRange", "p.179-180"), P("text", ".")]),
    ], subtype="bibliographic_reference"),
    R("copies", [
        T("Two copies:\n"), S("copyNumber", "1.", n=1), T(" "), S("holdingsCode", "Y."), T("\n"),
        S("copyNumber", "2.", n=2), T(" "), S("holdingsCode", "B."), T("  "),
        S("ref", [P("text", "Inserted at end of his: "),
                  P("title", "Christmas-eve\nand Easter-day", level="m"), P("text", ".  "),
                  P("placeName", "London", key="London"), P("text", ", "),
                  P("date", "1850", when=1850), P("text", ".  Copy "), P("num", "1", quantity=1),
                  P("text", ".")],
          style=["underline"], role="inserted_in",
          target="Browning, Robert. Christmas-eve and Easter-day. London, 1850. Copy 1"),
    ]),
], item="pamphlet")

popiad = card([
    R("main_entry", [S("persName", "Pope, Alexander", key="Pope, Alexander", role="subject"),
                     T(".  ")]),
    R("body", [
        T("["), S("persName", "Curll, Edmund", key="Curll, Edmund", role="attributed_author"),
        T("]   "), S("title", "The\nPopiad", level="m"), T(".   "),
        S("imprint", [P("pubPlace", "London"), P("text", ", "), P("date", "1728", when=1728),
                      P("text", ".")]),
        T("   "), S("dimensions", "16cm.", quantity=16, unit="cm"),
        T("   "), S("edition", "1st ed."),
    ], same_line=True),
    R("note", [
        S("ref", [P("text", "With: "),
                  P("persName", "Swift, Jonathan", style=["underline"], key="Swift, Jonathan",
                    role="author"),
                  P("text", ",  ", style=["underline"]),
                  P("title", "Cadenus and Vanessa", style=["underline"], level="m"),
                  P("text", ".\n", style=["underline"]),
                  P("placeName", "London", style=["underline"], key="London"),
                  P("text", ": For ", style=["underline"]),
                  P("persName", "T. Warner", style=["underline"], key="Warner, T.",
                    role="publisher"),
                  P("text", ", ", style=["underline"]),
                  P("date", "1726", style=["underline"], when=1726, cert="medium",
                    reason="6 or 8"),
                  P("text", ".")],
          role="with", target="Swift, Jonathan. Cadenus and Vanessa. London, 1726"),
    ], subtype="with"),
], notes=["A line from the next card (\"POPE, ALEXANDER\") shows below the border; not encoded."])

poole = card([
    R("tracing", [T("m.b.")], place="top_right"),
    R("main_entry", [S("persName", "Poole, Reginald Stuart", key="Poole, Reginald Stuart",
                       role="author")]),
    R("body", [
        S("num", "6", quantity=6), T(" "),
        S("docType", "A. L. S.", expan="Autograph letters signed"), T(" to "),
        S("orgName", "Macmillan and co.", key="Macmillan and Co.", role="recipient"), T(".\n"),
        S("date", "Nov. 20, 1861 - July 9, 1862", **{"from": "1861-11-20", "to": "1862-07-09"}),
        T(".  "),
        S("extent", [P("text", "1"), P("text", "6", cert="medium", reason="could be 5"),
                     P("text", " p.")], quantity=16, unit="p."),
    ], indent=2),
], item="letters")

scott = card([
    R("main_entry", [S("persName", "Scott, Sir Walter", key="Scott, Walter, Sir", role="author"),
                     T(".")]),
    R("body", [
        S("title", "The history of Scotland", level="m"), T(".   "),
        S("imprint", [P("pubPlace", "London"), P("text", ": For "),
                      P("orgName", "Long-\nman, Rees, Orme, Brown, & Green",
                        key="Longman, Rees, Orme, Brown, & Green", role="publisher"),
                      P("text", "; and "),
                      P("persName", "J. Taylor", key="Taylor, J.", role="publisher"),
                      P("text", ",\n"), P("date", "1830", when=1830), P("text", ".")]),
        T("   "), S("extent", "2 v.", quantity=2, unit="v."),
        T("   "), S("dimensions", "18cm.", quantity=18, unit="cm"), T("   "),
        S("series", [P("text", "("), P("title", "The Cabinet cyclopaedia", level="s"),
                     P("text", ".)")]),
        T("\n"), S("edition", "1st ed."), T(", issue with imprint date \""),
        S("date", "1830", when=1830), T("\" on en-\ngraved title-page."),
    ], indent=3),
    R("note", [T("With errata slips in each volume; errata on p.6,\n23 and 60 of v.1. corrected.")],
      subtype="physical"),
    R("holdings", [S("holdingsCode", "Y.")]),
])

FIXTURE = {
    "test-p0001-r6c2": wise_byron,
    "test-p0001-r0c2": winters,
    "test-p0005-r2c2": browning,
    "v3-p0545-r2c0": popiad,
    "v3-p0540-r1c0": poole,
    "v3-p0704-r2c1": scott,
}

if __name__ == "__main__":
    out = Path(__file__).with_name("fixture_cards.json")
    out.write_text(json.dumps({"results": FIXTURE}, indent=1, ensure_ascii=False), encoding="utf-8")
    print("wrote", out)
