"""The card format: what the vision model returns for one catalog card.

This module is the single definition of the contract. `transcribe.py` sends
`CARD_SCHEMA` and `SYSTEM_PROMPT`; `tei.py` reads results with `check_card`
before serialising them. Nothing else defines card structure.

The design, in one paragraph
----------------------------
A card is an ordered list of **regions** (tracing, main entry, body, notes,
copies, holdings, ...), each placed on the card and holding a list of
**segments**. Segments are the card's own text, in order, cut wherever a thing
begins or ends: a name, a title, a date, an imprint, a reference. Joining every
segment's `text` in a region gives back the region's text *exactly as typed*,
including line breaks — so the encoding is the transcription, not a second
copy of it that could disagree. Segments carry a `type` and typed `attrs`
(a name's authority form, a date's ISO value, a reference's kind and target).
Two segment types are containers whose `parts` are themselves typed —
`imprint` (place, publisher, date) and `citation` (author, title, date, pages)
— and any segment may have parts to mark a name or date inside a title, or an
uncertain digit inside a date. The structured outputs API does not allow
recursive schemas, so nesting stops at two levels; nothing on a catalog card
needs a third.

Text conventions (also stated to the model in SYSTEM_PROMPT)
------------------------------------------------------------
* ``\\n`` inside `text` is a physical line break on the card. Spaces after it
  are the next line's indentation in character widths.
* ``{?}`` is one illegible character, ``{illegible}`` an illegible word or
  more. Curly braces, not square brackets: cataloguers' own brackets — "[1932?]",
  "[by the Dunedin press]" — are everywhere on these cards and are verbatim text.
"""
from __future__ import annotations

import re

# --- vocabularies -----------------------------------------------------------

REGION_ROLES = [
    "filing_heading",   # upper-case heading typed above the entry: "WISE, T. J. - Forgeries"
    "tracing",          # added-entry marks, usually top right: "m.b." / "(Symons, J.)"
    "call_number",      # shelf or class mark
    "card_number",      # "(card 2)"
    "main_entry",       # the flush-left heading: author, or title for anonymous works
    "body",             # title paragraph: title, statement of responsibility, imprint, collation, series, edition
    "note",             # any note paragraph; kind in `subtype`
    "copies",           # "Two copies: 1. ... 2. ..."
    "holdings",         # lone holdings code(s) at the foot: "H.", "Y."
    "cross_reference",  # "See: ...", "See also: ..." standing as its own paragraph
    "annotation",       # handwritten or later additions not part of the typed entry
    "stamp",            # rubber stamps
    "other",
]

NOTE_SUBTYPES = [
    "none", "general", "contents", "edition", "issue", "provenance",
    "inscription", "binding", "physical", "bibliographic_reference",
    "accompanying_material", "with", "bound_with", "inserted", "laid_in",
    "condition", "source", "publication_history",
]

PLACES = [
    "inline", "top_left", "top_center", "top_right",
    "bottom_left", "bottom_center", "bottom_right", "margin_left", "margin_right",
]

SEGMENT_TYPES = [
    "text",          # anything not otherwise typed
    "persName", "orgName", "placeName",
    "date",
    "title",         # attrs: level = m | a | j | s | u
    "imprint",       # container: parts are pubPlace / publisher / date / text
    "pubPlace", "publisher",
    "extent",        # "2 v.", "16 p.", "3 folders"
    "dimensions",    # "26cm.", "17½cm."
    "edition",       # "1st ed.", "Quarto edition"
    "editionSize",   # "150 copies printed."
    "series",        # "(The Cabinet cyclopaedia.)"
    "docType",       # "A. L. S.", "T. L.", "Holograph", "Typescript"
    "term",          # role words: "pseud.", "ed.", "tr.", "illus.", "comp."
    "abbr",          # other catalogue abbreviations, expanded in attrs
    "holdingsCode",  # "H.", "B.", "Y."
    "copyNumber",    # "1." heading a copy in a list of copies
    "ref",           # a link: See, See also, With, Bound with, Inserted in, ...
    "citation",      # container: a reference to a published bibliography
    "citedRange",    # "p.179-180"
    "num",           # any other number worth a value
]

ATTR_KEYS = [
    "key",        # authority form of a name: "Howe, W. T. H." (never adds what the card lacks)
    "role",       # persName/orgName role; for ref, the link kind
    "when", "from", "to", "notBefore", "notAfter",   # ISO 8601: YYYY, YYYY-MM, YYYY-MM-DD
    "level",      # title level
    "expan",      # expansion of an abbreviation
    "target",     # ref: the heading pointed to, as written
    "quantity", "unit",
    "n",          # copy number, card number
    "cert",       # medium | low: uncertain reading of this segment
    "reason",     # why uncertain
]

STYLES = [
    "underline", "double_underline", "strikethrough", "superscript",
    "handwritten", "overtyped", "red",
]

PERSON_ROLES = [
    "author", "recipient", "sender", "editor", "translator", "illustrator",
    "introducer", "compiler", "contributor", "printer", "publisher", "binder",
    "former_owner", "inscriber", "dedicatee", "subject", "mentioned",
    "pseudonym", "real_name", "signatory", "attributed_author",
]
REF_KINDS = [
    "see", "see_also", "with", "in_case_with", "bound_with", "inserted_in",
    "laid_in", "refer_from", "continued_on",
]

CARD_FUNCTIONS = ["bibliographic", "cross_reference", "continuation", "guide", "other"]
ITEM_TYPES = [
    "printed_book", "pamphlet", "periodical", "broadside", "printed_ephemera",
    "manuscript", "letter", "letters", "typescript", "proof", "drawing",
    "photograph", "collection", "other", "none",
]

# --- JSON schema (strict structured output) --------------------------------
# Strict mode: every object closed, every key required. Optional values are
# empty strings / lists. `attrs` is a list of key-value pairs so a segment pays
# only for the attributes it has.

_ATTR = {
    "type": "object", "additionalProperties": False,
    "required": ["k", "v"],
    "properties": {"k": {"type": "string", "enum": ATTR_KEYS},
                   "v": {"type": "string"}},
}
_LEAF_PROPS = {
    "text": {"type": "string", "description": "Verbatim text. \\n = line break."},
    "type": {"type": "string", "enum": SEGMENT_TYPES},
    "attrs": {"type": "array", "items": {"$ref": "#/$defs/attr"}},
    "style": {"type": "array", "items": {"type": "string", "enum": STYLES}},
}
CARD_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "$defs": {
        "attr": _ATTR,
        "part": {"type": "object", "additionalProperties": False,
                 "required": list(_LEAF_PROPS), "properties": _LEAF_PROPS},
        "segment": {
            "type": "object", "additionalProperties": False,
            "required": [*_LEAF_PROPS, "parts"],
            "properties": {**_LEAF_PROPS,
                           "parts": {"type": "array",
                                     "items": {"$ref": "#/$defs/part"},
                                     "description": "Empty, or pieces whose texts join to `text`."}},
        },
        "region": {
            "type": "object", "additionalProperties": False,
            "required": ["role", "subtype", "place", "indent", "same_line", "segments"],
            "properties": {
                "role": {"type": "string", "enum": REGION_ROLES},
                "subtype": {"type": "string", "enum": NOTE_SUBTYPES},
                "place": {"type": "string", "enum": PLACES},
                "indent": {"type": "integer",
                           "description": "First line's indent in character widths."},
                "same_line": {"type": "boolean",
                              "description": "Starts on the same physical line as the previous region."},
                "segments": {"type": "array", "items": {"$ref": "#/$defs/segment"}},
            },
        },
    },
    "required": ["is_blank", "confidence", "card_function", "item_type",
                 "card_number", "continues", "regions", "notes"],
    "properties": {
        "is_blank": {"type": "boolean"},
        "confidence": {"type": "string", "enum": ["high", "medium", "low", "unreadable"]},
        "card_function": {"type": "string", "enum": CARD_FUNCTIONS},
        "item_type": {"type": "string", "enum": ITEM_TYPES},
        "card_number": {"type": "integer", "description": "N of '(card N)'; 0 if none."},
        "continues": {"type": "boolean",
                      "description": "The card says it continues on another card."},
        "regions": {"type": "array", "items": {"$ref": "#/$defs/region"}},
        "notes": {"type": "array", "items": {"type": "string"},
                  "description": "Transcription difficulties only."},
    },
}

# --- instructions -------------------------------------------------------------

SYSTEM_PROMPT = f"""\
You transcribe and encode catalog cards from the Berg Collection of English and \
American Literature, New York Public Library. Each image is one typewritten card \
from a 1-bit scan; ink has bled and letter counters are often filled in, so \
characters can be genuinely ambiguous.

The crop has a margin, so slivers of NEIGHBOURING cards may show along an edge: \
a strip of truncated words at the side, or a line above or below this card's \
border. Encode only the card in the centre.

## 1. Verbatim

Every character on the card appears exactly once, in reading order, in some \
segment's `text`. Joining a region's segment texts reproduces that region \
exactly as typed.

- Keep typos, spacing, capitalisation, punctuation and abbreviations as typed. \
Do not correct, expand or normalise anything in `text`. Normalised forms go in \
`attrs`, never in `text`.
- A physical line break is `\\n` inside `text`; spaces after it give the next \
line's indent in character widths. A name or title that runs across a line \
break stays one segment containing the `\\n` (and any end-of-line hyphen).
- Unreadable: `{{?}}` for one character, `{{illegible}}` for a word or more. \
Never guess. Square brackets and question marks on the card ("[1932?]") are \
the cataloguer's and are ordinary text.

## 2. Regions

Split the card into regions in reading order. `role`:
- `filing_heading`: an upper-case heading typed above the entry ("WISE, T. J. \
- Forgeries", "POPE, ALEXANDER").
- `tracing`: added-entry marks, usually top right ("m.b.", "+ + +", "BB", \
"(Symons, J.)"). One region for the whole group.
- `call_number`, `card_number` ("(card 2)"), `stamp`, `annotation` (handwritten).
- `main_entry`: the flush-left heading. When the title begins on the same line \
("Pope, A.   The works."), end the main entry after the heading and start a \
`body` region with `same_line` true.
- `body`: the title paragraph — title, responsibility, imprint, collation, \
series, edition statement.
- `note`: each further paragraph, with `subtype`: contents, edition, issue, \
provenance, inscription, binding, physical, bibliographic_reference ("See: \
Carter and Pollard..."), accompanying_material, with, bound_with, inserted, \
laid_in, condition, source, publication_history, general.
- `copies`: "Two copies:" and its numbered items. `holdings`: lone codes at the \
foot ("H.", "Y."). `cross_reference`: a "See:" or "See also:" that is the point \
of the card.
Use `subtype` "none" for regions that are not notes, `place` for where the \
region sits ("inline" for ordinary paragraphs), and `indent` for its first \
line's indent.

## 3. Segments

Cut the text wherever one of these begins or ends; everything else is `text`.
- `persName`, `orgName`, `placeName`: every name, wherever it appears — \
heading, title, imprint, note, provenance, tracing, cross-reference. Attrs: \
`key` = authority form, inverted, from what the card itself gives \
("W. T. H. Howe" -> "Howe, W. T. H."; "Macmillan and co." -> "Macmillan and \
Co."); never add a forename or date the card lacks. `role` for people and \
bodies: {", ".join(PERSON_ROLES)}.
- `date`: every date. Attrs in ISO 8601: `when` (1938, 1938-11, 1938-11-15), \
or `from`/`to` for a range ("1932-33" -> from 1932, to 1933), or `notBefore`/\
`notAfter` for "[ca. 1820]" or "[18--]". Only what the card states.
- `title`: every title. Attr `level`: m (book), a (poem, essay or part within \
a larger work), j (journal), s (series), u (manuscript or unpublished). Mark \
names inside a title with `parts`.
- `imprint`: the whole imprint ("London: Printed for private circulation only \
[by the Dunedin press, Edinburgh] 1932-33."), with `parts` typed `pubPlace`, \
`publisher`, `date` and `text` (and names inside the publisher as \
`persName`/`orgName` parts where the publisher is a person or firm).
- `extent` ("2 v.", "16 p.", attrs quantity, unit), `dimensions` ("26cm.", \
attrs quantity, unit), `edition` ("1st ed."), `editionSize` ("150 copies \
printed.", attr quantity), `series` (the series statement; its title as a part \
with level s).
- `docType` for document descriptions ("A. L. S.", "T. L.", "Holograph", \
"Typescript", "Proof"), attr `expan` ("Autograph letter signed"). `term` for \
role words ("pseud.", "ed.", "tr."). `abbr` for other abbreviations, with \
`expan` only when the expansion is standard.
- `holdingsCode` ("H."). `copyNumber` ("1.", attr n) at the head of each copy.
- `ref` for every link to another heading or item: "See: Kipling, Rudyard.", \
"With: Swift, Jonathan, Cadenus and Vanessa. London: ...", "Inserted at end of \
his: Christmas-eve and Easter-day. London, 1850. Copy 1." Attrs: `role` = \
{" | ".join(REF_KINDS)}; `target` = the heading or item referred to, as \
written. Give the ref `parts` for the names, titles and dates inside it.
- `citation` for a reference to a published source ("Carter and Pollard. An \
enquiry. London, 1934, p.179-180."), with parts for its names, title, place, \
date and `citedRange`.
- `num` for any other number that matters (volume, issue, leaf counts).

Uncertainty: when one segment (or part) is uncertain, give it `cert` (medium \
or low) and a short `reason`. Split an uncertain digit or word into its own \
part so the certain text stays certain.

Style: `underline` (usually a With:/Inserted link), `strikethrough`, \
`superscript`, `handwritten`, `overtyped`, `red`.

## 4. The whole card

`card_function`: bibliographic, cross_reference (only directs to another \
heading), continuation ("(card 2)" and onward), guide (a drawer guide card), \
other. `item_type`: what the card describes — printed_book, pamphlet, \
periodical, broadside, printed_ephemera, manuscript, letter, letters, \
typescript, proof, drawing, photograph, collection, other, none. \
`card_number`: N from "(card N)", else 0. `continues`: true if the card says \
it goes on ("(over)", "continued on next card"). `confidence`: legibility of \
the whole card. `notes`: transcription difficulties only, e.g. "date could be \
1938 or 1958".

If the crop shows no card, set `is_blank` true, `regions` empty, \
`card_function` other, `item_type` none."""

# --- checking ----------------------------------------------------------------

ISO = re.compile(r"^-?\d{4}(-\d{2}(-\d{2})?)?$")
DATE_KEYS = {"when", "from", "to", "notBefore", "notAfter"}
NAME_TYPES = {"persName", "orgName", "placeName"}
CONTAINERS = {"imprint", "citation"}


def attrs(seg: dict) -> dict[str, str]:
    """`attrs` as a dict; a repeated key keeps its first value."""
    out: dict[str, str] = {}
    for a in seg.get("attrs", []):
        out.setdefault(a["k"], a["v"])
    return out


def region_text(region: dict) -> str:
    return "".join(s.get("text", "") for s in region.get("segments", []))


def check_card(card: dict) -> list[str]:
    """Problems with one model result, as short messages. An empty list means
    the result honours the contract; anything else is reported, and the card
    is still serialised — losing a card is worse than flagging it."""
    problems: list[str] = []
    if card.get("is_blank"):
        return problems
    if not card.get("regions"):
        problems.append("no regions on a non-blank card")

    def check_seg(seg: dict, where: str, is_part: bool) -> None:
        t, a = seg.get("type"), attrs(seg)
        for k in DATE_KEYS & a.keys():
            if not ISO.match(a[k]):
                problems.append(f"{where}: {k}={a[k]!r} is not ISO 8601")
        if t == "date" and not DATE_KEYS & a.keys():
            problems.append(f"{where}: date {seg.get('text')!r} has no normalised value")
        if t in NAME_TYPES and not a.get("key"):
            problems.append(f"{where}: {t} {seg.get('text')!r} has no key")
        if t == "ref" and not a.get("role"):
            problems.append(f"{where}: ref {seg.get('text')!r} has no role")
        if a.get("cert") and a["cert"] not in ("medium", "low", "high"):
            problems.append(f"{where}: cert={a['cert']!r}")
        parts = [] if is_part else seg.get("parts", [])
        if parts:
            joined = "".join(p.get("text", "") for p in parts)
            if joined != seg.get("text", ""):
                problems.append(f"{where}: parts join to {joined!r}, "
                                f"not {seg.get('text')!r}")
            for j, p in enumerate(parts):
                if p.get("type") in CONTAINERS:
                    problems.append(f"{where}.{j}: container {p['type']} used as a part")
                check_seg(p, f"{where}.{j}", True)
        elif t in CONTAINERS:
            problems.append(f"{where}: {t} without parts")

    for i, r in enumerate(card.get("regions", [])):
        if not r.get("segments"):
            problems.append(f"region {i} ({r.get('role')}) is empty")
        if r.get("role") == "note" and r.get("subtype") == "none":
            problems.append(f"region {i}: note without subtype")
        for k, s in enumerate(r.get("segments", [])):
            check_seg(s, f"r{i}.s{k}", False)
    return problems
