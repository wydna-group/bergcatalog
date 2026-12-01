"""Check a built catalogue file: valid TEI, every card present, every card encoded.

    python -m bergcat.validate data/out/site/catalog.xml
    python -m bergcat.validate catalog.xml --expect v2 v3 v4      # every grid cell present?

Reports, and exits non-zero on any of:
  * tei_all violations (schema/tei_all.rng)
  * duplicate xml:ids, or pointers (@ref, @target, @facs, @prev) to ids that do not exist
  * cards missing: a segmented grid cell of an --expect source with no card div
  * cards not encoded: a non-blank card with no transcription, or a machine
    reading whose transcription is empty
  * with --complete: any card still "not yet transcribed" or read only by OCR
Also prints what the file holds — cards by state and source, and how many
names, dates, titles, imprints and references are tagged — so a build that is
valid but thin is visible at a glance.
"""
from __future__ import annotations

import argparse
import collections
import json
import sys
from pathlib import Path

from lxml import etree

from . import config

TEI_NS = "http://www.tei-c.org/ns/1.0"
T = "{%s}" % TEI_NS
XML_ID = "{http://www.w3.org/XML/1998/namespace}id"
NS = {"t": TEI_NS}
RNG = config.ROOT / "schema" / "tei_all.rng"


def read_back(el: etree._Element) -> str:
    """A transcription region's text as typed on the card: <lb/> -> newline,
    <space/> -> spaces, <gap/> -> its marker, expansions dropped. Whitespace
    after <lb/> and around the region's content is file layout and ignored."""
    out: list[str] = []

    def walk(e):
        tag = etree.QName(e).localname
        if tag == "lb":
            out.append("\n")
            out.append((e.tail or "").lstrip())
            return
        if tag == "space":
            out.append(" " * int(e.get("quantity", "1")))
        elif tag == "gap":
            out.append("{?}" if e.get("unit") == "character" else "{illegible}")
        elif tag != "expan" and not isinstance(e, etree._Comment):
            out.append(e.text or "")
            for c in e:
                walk(c)
        out.append(e.tail or "")

    out.append(el.text or "")
    for c in el:
        walk(c)
    return "".join(out).strip()


def card_state(card: etree._Element) -> str:
    for tok in (card.get("ana") or "").split():
        if tok.startswith("#status-"):
            return tok[len("#status-"):]
    return card.get("status", "?")


def expected_ids(specs: list[str]) -> set[str]:
    from .tei import parse_source
    ids = set()
    for spec in specs:
        volume, pages = parse_source(spec)
        grids = json.loads((config.CARDS_DIR / f"{volume}-grids.json").read_text(encoding="utf-8"))
        for g in grids:
            pg = g["pdf_page"]
            if pages is not None and (pg - 1) not in pages:
                continue
            for c in g["cells"]:
                ids.add(f"{volume}-p{pg:04d}-r{c['row']}c{c['col']}")
    return ids


def validate(path: Path, expect: list[str] | None = None, max_errors: int = 30,
             complete: bool = False) -> int:
    problems = 0
    parser = etree.XMLParser(huge_tree=True, remove_blank_text=False)
    tree = etree.parse(str(path), parser)
    root = tree.getroot()

    print(f"{path}  ({path.stat().st_size / 1e6:.1f} MB)")

    # 1. schema
    rng = etree.RelaxNG(etree.parse(str(RNG)))
    if rng.validate(tree):
        print("  tei_all: valid")
    else:
        errs = list(rng.error_log)
        problems += len(errs)
        print(f"  tei_all: {len(errs)} errors")
        for msg, n in collections.Counter(e.message for e in errs).most_common(max_errors):
            first = next(e.line for e in errs if e.message == msg)
            print(f"    {n:6} x  {msg}   (first at line {first})")

    # 2. ids and pointers
    ids = collections.Counter(e.get(XML_ID) for e in root.iter() if e.get(XML_ID))
    dups = [i for i, n in ids.items() if n > 1]
    if dups:
        problems += len(dups)
        print(f"  duplicate xml:ids: {len(dups)}  e.g. {dups[:5]}")
    dangling = collections.Counter()
    for e in root.iter():
        for att in ("ref", "target", "facs", "prev", "next", "hand", "ana"):
            for tok in (e.get(att) or "").split():
                if tok.startswith("#") and tok[1:] not in ids:
                    dangling[att] += 1
    if dangling:
        problems += sum(dangling.values())
        print(f"  pointers to missing ids: {dict(dangling)}")

    # 3. cards
    cards = [d for d in root.iter(T + "div") if d.get("type") == "card"]
    states = collections.Counter(card_state(c) for c in cards)
    resp = collections.Counter()
    empty, thin = [], []
    for c in cards:
        if card_state(c) in ("blank", "unread"):
            continue
        trans = c.find("t:div[@type='transcription']", NS)
        if trans is None:
            empty.append(c.get(XML_ID))
            continue
        resp[trans.get("resp", "?")] += 1
        if not any(read_back(r) for r in trans):
            thin.append(c.get(XML_ID))
    print(f"  cards: {len(cards)}  " + "  ".join(f"{k} {v}" for k, v in sorted(states.items()))
          + "   read by: " + "  ".join(f"{k} {v}" for k, v in sorted(resp.items())))
    if empty:
        problems += len(empty)
        print(f"  non-blank cards with no transcription: {len(empty)}  e.g. {empty[:5]}")
    if thin:
        problems += len(thin)
        print(f"  cards whose transcription is empty: {len(thin)}  e.g. {thin[:5]}")
    if complete:
        unfinished = states.get("unread", 0) + resp.get("#ocr", 0)
        if unfinished:
            problems += unfinished
            print(f"  --complete: {states.get('unread', 0)} cards not yet transcribed, "
                  f"{resp.get('#ocr', 0)} read only by Tesseract")
    checks = sum(1 for c in cards if c.find("t:note[@type='check']", NS) is not None)
    if checks:
        print(f"  cards carrying <note type=\"check\"> (model broke its contract; review): {checks}")

    if expect:
        want = expected_ids(expect)
        have = {c.get(XML_ID) for c in cards}
        missing = sorted(want - have)
        print(f"  expected {len(want)} cards from {' '.join(expect)}: "
              f"{len(want & have)} present, {len(missing)} missing")
        if missing:
            problems += len(missing)
            print(f"    e.g. {missing[:8]}")

    # 4. what is encoded
    body = root.find("t:text", NS)
    tagged = collections.Counter()
    for t in body.iter(T + "div"):
        if t.get("type") != "transcription":
            continue
        for e in t.iter():
            if isinstance(e, etree._Comment):
                continue
            name = etree.QName(e).localname
            if name == "bibl":
                name = f"bibl[{e.get('type')}]"
            tagged[name] += 1
    keys = ["persName", "orgName", "placeName", "date", "title", "bibl[imprint]",
            "bibl[reference]", "ref", "measure", "term", "abbr", "num", "unclear", "gap"]
    print("  tagged in transcriptions: " + ", ".join(f"{k} {tagged[k]}" for k in keys))
    so = root.find("t:standOff", NS)
    if so is not None:
        n = collections.Counter(etree.QName(e).localname
                                for e in so.iter(T + "person", T + "org", T + "place"))
        print(f"  authority entries: person {n['person']}, org {n['org']}, place {n['place']}")
    desc = collections.Counter(etree.QName(e).localname
                               for e in body.iter(T + "biblStruct", T + "msDesc"))
    print(f"  descriptions: biblStruct {desc['biblStruct']}, msDesc {desc['msDesc']}")

    print("  OK" if not problems else f"  {problems} problems")
    return 1 if problems else 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("tei", type=Path)
    ap.add_argument("--expect", nargs="*", metavar="SOURCE",
                    help="sources whose every segmented card must be present: v2, v3:537-547")
    ap.add_argument("--complete", action="store_true",
                    help="also fail unless every card was read by the vision model")
    args = ap.parse_args()
    return validate(args.tei, args.expect, complete=args.complete)


if __name__ == "__main__":
    sys.exit(main())
