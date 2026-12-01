"""Card format (`schema.py`) -> TEI P5.

One card yields two views, both built from the same tagged segments:

* `<div type="transcription">` — the card as typed, region by region, with
  every name, title, date, imprint, reference and abbreviation tagged in place
  and the original lineation kept as <lb/>.
* `<listBibl type="description">` — a `<biblStruct>` (printed items) or
  `<msDesc>` (manuscripts, letters, typescripts) assembled from those same
  tagged pieces. Nothing in it is read a second time, so the two views cannot
  disagree about a name or a date.

Names are gathered into an authority list (`<standOff>`): every persName,
orgName and placeName points at one entry per authority key, so "Howe,
W. T. H." on a provenance note and in a tracing resolve to the same person.

Element choices are those `tei_all` accepts in each context; `tests` validate
the output against it (schema/tei_all.rng).
"""
from __future__ import annotations

import html
import re
import unicodedata
from dataclasses import dataclass, field

from .schema import attrs

MS_TYPES = {"manuscript", "letter", "letters", "typescript", "drawing", "collection"}
NAME_EL = {"persName": "person", "orgName": "org", "placeName": "place"}


def esc(s: str) -> str:
    return html.escape(s or "", quote=False)


def qa(s: str) -> str:
    return html.escape(s or "", quote=True)


def slug(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    s = re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")
    return s or "x"


# --- authority list -----------------------------------------------------------

@dataclass
class Authority:
    """One entry per (kind, key). Ids are slugs; a slug clash between two
    different keys gets a numeric suffix rather than silently merging them."""
    entries: dict[tuple[str, str], str] = field(default_factory=dict)
    forms: dict[str, set[str]] = field(default_factory=dict)
    cards: dict[str, list[str]] = field(default_factory=dict)
    _used: set[str] = field(default_factory=set)

    def ref(self, kind: str, key: str, form: str, card_id: str) -> str:
        k = (kind, key.strip())
        if k not in self.entries:
            base = f"{kind}-{slug(key)}"
            xid, n = base, 2
            while xid in self._used:
                xid, n = f"{base}-{n}", n + 1
            self._used.add(xid)
            self.entries[k] = xid
        xid = self.entries[k]
        self.forms.setdefault(xid, set()).add(" ".join(form.split()))
        self.cards.setdefault(xid, [])
        if card_id not in self.cards[xid]:
            self.cards[xid].append(card_id)
        return xid

    def to_xml(self, indent: str = "    ") -> str:
        if not self.entries:
            return ""
        lists = {"person": [], "org": [], "place": []}
        for (kind, key), xid in sorted(self.entries.items(), key=lambda kv: kv[0][1].lower()):
            name_el = {"person": "persName", "org": "orgName", "place": "placeName"}[kind]
            variants = "".join(
                f'\n{indent}      <{name_el} type="variant">{esc(f)}</{name_el}>'
                for f in sorted(self.forms.get(xid, ())) if f != key)
            cards = " ".join("#" + c for c in self.cards.get(xid, []))
            lists[kind].append(
                f'{indent}    <{kind} xml:id="{xid}">\n'
                f'{indent}      <{name_el} type="authority">{esc(key)}</{name_el}>{variants}\n'
                f'{indent}      <linkGrp type="cards"><ptr target="{qa(cards)}"/></linkGrp>\n'
                f"{indent}    </{kind}>")
        out = [f"{indent}<standOff>"]
        for kind, wrap in (("person", "listPerson"), ("org", "listOrg"), ("place", "listPlace")):
            if lists[kind]:
                out.append(f"{indent}  <{wrap}>\n" + "\n".join(lists[kind]) + f"\n{indent}  </{wrap}>")
        out.append(f"{indent}</standOff>")
        return "\n".join(out)


# --- text ---------------------------------------------------------------------

_MARK = re.compile(r"\{\?\}|\{illegible\}|\n *| {3,}")


def text_xml(text: str, lineation: bool = True) -> str:
    """Verbatim text -> TEI: line breaks to <lb/> (with the new line's indent),
    long space runs to <space/>, {?} / {illegible} to <gap/>."""
    out, pos = [], 0
    for m in _MARK.finditer(text):
        out.append(esc(text[pos:m.start()]))
        tok = m.group()
        if tok == "{?}":
            out.append('<gap reason="illegible" unit="character" quantity="1"/>')
        elif tok == "{illegible}":
            out.append('<gap reason="illegible" unit="word"/>')
        elif tok.startswith("\n"):
            if lineation:
                out.append("<lb/>")
                if len(tok) > 1:
                    out.append(f'<space quantity="{len(tok) - 1}" unit="chars"/>')
            elif text[:m.start()].endswith("-"):
                pass    # "Long-\nman": an end-of-line hyphen joins, it does not space
            else:
                out.append(" ")
        else:
            out.append(f'<space quantity="{len(tok)}" unit="chars"/>' if lineation else " ")
        pos = m.end()
    out.append(esc(text[pos:]))
    return "".join(out)


# --- segments -------------------------------------------------------------------
#
# What may appear inside an element depends on the element, so every segment
# is encoded knowing where it sits:
#   "bibl"    directly inside <bibl> or <imprint>: imprint parts (<pubPlace>,
#             <publisher>, <edition>, <citedRange>) are allowed
#   "phrase"  inside a phrase-only element (a name, date, measure, <fw>, ...):
#             no <bibl>, no imprint parts
#   "para"    paragraph content (<ab>, <note>, <item>, <title>, <ref>, <hi>...):
#             <bibl> allowed, imprint parts not
# Where the natural element is not allowed, the same information goes in an
# element that is: <rs type="pubPlace">, <seg type="imprint">. Styles and
# uncertainty wrap an element's content, never the element, so they cannot
# displace it from the one place it is allowed.

PHRASE_ONLY = {"persName", "orgName", "placeName", "date", "measure", "abbr", "num",
               "roleName", "rs", "seg", "author", "pubPlace", "publisher", "edition",
               "citedRange", "term", "choice", "fw", "extent"}


@dataclass
class Ctx:
    card_id: str
    auth: Authority
    lineation: bool = True
    parent: str = "para"          # "bibl" | "phrase" | "para"

    def at(self, parent: str) -> "Ctx":
        return Ctx(self.card_id, self.auth, self.lineation, parent)


def _date_attrs(a: dict) -> str:
    return "".join(f' {k}="{qa(a[k])}"' for k in ("when", "from", "to", "notBefore", "notAfter")
                   if a.get(k) and ISO_DATE.match(a[k]))


ISO_DATE = re.compile(r"^-?\d{4}(-\d{2}(-\d{2})?)?$")


def _q(a: dict) -> str:
    out = ""
    if a.get("quantity") and re.fullmatch(r"\d+(\.\d+)?", a["quantity"]):
        out += f' quantity="{qa(a["quantity"])}"'
    if a.get("unit"):
        out += f' unit="{qa(a["unit"])}"'
    return out


def tag_for(t: str, a: dict, parent: str) -> str:
    """The element a segment type becomes in this context ('' for plain text)."""
    if t in NAME_EL or t in ("date", "title", "ref"):
        return t
    if t in ("imprint", "citation"):
        return "bibl" if parent == "para" else "seg"
    if t in ("pubPlace", "publisher", "citedRange"):
        return t if parent == "bibl" else "rs"
    if t == "edition":
        return "edition" if parent == "bibl" else "seg"
    if t == "series":
        return "seg"
    if t in ("extent", "dimensions", "editionSize"):
        return "measure"
    if t == "docType":
        return "term"
    if t == "abbr":
        return "choice" if a.get("expan") else "abbr"
    if t == "term":
        return "roleName"
    if t == "holdingsCode":
        return "abbr"
    if t in ("copyNumber", "num"):
        return "num"
    return ""


def _inherit(p: dict, styles: list, a: dict) -> dict:
    """A container's style and uncertainty, handed down to one of its parts."""
    q = dict(p)
    q["style"] = list(p.get("style", [])) + [s for s in styles if s not in p.get("style", [])]
    if a.get("cert") in ("medium", "low") and not attrs(p).get("cert"):
        q["attrs"] = list(p.get("attrs", [])) + [{"k": "cert", "v": a["cert"]}] + (
            [{"k": "reason", "v": a["reason"]}] if a.get("reason") else [])
    return q


def seg_xml(seg: dict, ctx: Ctx) -> str:
    t = seg.get("type", "text")
    a = attrs(seg)
    parts = seg.get("parts") or []
    tag = tag_for(t, a, ctx.parent)
    # plain text has no element of its own, so its parts sit where it sits
    child = ctx if not tag else ctx.at(
        "bibl" if tag == "bibl" else "phrase" if tag in PHRASE_ONLY else "para")
    styles = list(seg.get("style", []))

    if parts and tag == "bibl":
        # imprint parts must be the bibl's own children: style and doubt go down
        inner = "".join(seg_xml(_inherit(p, styles, a), child) for p in parts)
    else:
        text = seg.get("text", "")
        if (not ctx.lineation and t in NAME_EL and not parts and "-\n" in text
                and a.get("key")):
            # In the (unlineated) description, "Long-\nman" would read
            # "Long-man"; the authority form says what the name is. The
            # transcription keeps the hyphen as typed.
            inner = esc(a["key"])
        else:
            inner = ("".join(seg_xml(p, child) for p in parts) if parts
                     else text_xml(text, ctx.lineation))
        if a.get("cert") in ("medium", "low"):
            reason = f' reason="{qa(a["reason"])}"' if a.get("reason") else ""
            inner = f'<unclear cert="{a["cert"]}" resp="#vlm"{reason}>{inner}</unclear>'
        for st in styles:
            inner = _style(st, inner)
    # The opening tag is built after the content, so a ref can point at the
    # authority entry its own names have just created.
    return _wrap(t, tag, a, inner, seg, ctx)


def _wrap(t: str, tag: str, a: dict, inner: str, seg: dict, ctx: Ctx) -> str:
    if not tag:
        return inner
    if t in NAME_EL:
        key = a.get("key") or " ".join(seg.get("text", "").split())
        xid = ctx.auth.ref(NAME_EL[t], key, seg.get("text", ""), ctx.card_id)
        role = f' role="{qa(a["role"])}"' if a.get("role") else ""
        return f'<{tag} ref="#{xid}"{role}>{inner}</{tag}>'
    if t == "date":
        return f"<date{_date_attrs(a)}>{inner}</date>"
    if t == "title":
        lvl = a.get("level") if a.get("level") in ("m", "a", "j", "s", "u") else "m"
        return f'<title level="{lvl}">{inner}</title>'
    if t == "ref":
        kind = a.get("role") or "see"
        tgt = _ref_target(seg, ctx)
        tgt_attr = f' target="#{tgt}"' if tgt else ""
        heading = f' n="{qa(a["target"])}"' if a.get("target") else ""
        return f'<ref type="{qa(kind)}"{tgt_attr}{heading}>{inner}</ref>'
    if tag == "bibl":
        return f'<bibl type="{"imprint" if t == "imprint" else "reference"}">{inner}</bibl>'
    if tag in ("pubPlace", "publisher", "citedRange", "edition"):
        return f"<{tag}>{inner}</{tag}>"
    if tag == "rs":
        return f'<rs type="{t}">{inner}</rs>'
    if tag == "seg":
        return f'<seg type="{ {"citation": "reference"}.get(t, t) }">{inner}</seg>'
    if tag == "measure":
        return f'<measure type="{t}"{_q(a)}>{inner}</measure>'
    if t == "docType":
        core = (f"<choice><abbr>{inner}</abbr><expan>{esc(a['expan'])}</expan></choice>"
                if a.get("expan") else f"<abbr>{inner}</abbr>")
        return f'<term type="docType">{core}</term>'
    if tag == "choice":
        return f"<choice><abbr>{inner}</abbr><expan>{esc(a['expan'])}</expan></choice>"
    if t == "holdingsCode":
        return f'<abbr type="holdingsCode">{inner}</abbr>'
    if tag == "abbr":
        return f"<abbr>{inner}</abbr>"
    if tag == "roleName":
        return f'<roleName type="term">{inner}</roleName>'
    if t == "copyNumber":
        n = a.get("n") or re.sub(r"\D", "", seg.get("text", ""))
        val = f' value="{qa(n)}"' if n.isdigit() else ""
        return f'<num type="copy"{val}>{inner}</num>'
    if t == "num":
        v = a.get("quantity") or a.get("n") or ""
        val = f' value="{qa(v)}"' if re.fullmatch(r"-?\d+(\.\d+)?", v) else ""
        return f"<num{val}>{inner}</num>"
    return inner


def _ref_target(seg: dict, ctx: Ctx) -> str:
    """A See / See also / Refer-from ref points at the authority entry of the
    person or body it sends the reader to. Item-level links (With: a
    particular book) are resolved between cards by a later linking pass, not
    guessed here."""
    if attrs(seg).get("role") not in ("see", "see_also", "refer_from"):
        return ""
    for p in seg.get("parts") or []:
        if p.get("type") in ("persName", "orgName"):
            a = attrs(p)
            key = a.get("key") or " ".join(p.get("text", "").split())
            return ctx.auth.entries.get((NAME_EL[p["type"]], key.strip()), "")
    return ""


def _style(st: str, inner: str) -> str:
    if st == "strikethrough":
        return f'<del rend="strikethrough">{inner}</del>'
    if st == "handwritten":
        return f'<add hand="#hand-ms">{inner}</add>'
    if st == "overtyped":
        return f'<add rend="overtyped">{inner}</add>'
    rend = {"double_underline": "underline-double"}.get(st, st)
    return f'<hi rend="{rend}">{inner}</hi>'


# --- regions ----------------------------------------------------------------------

FW_ROLES = {"tracing": "tracing", "call_number": "callNumber", "card_number": "cardNumber"}
PLACE_ATTR = {"top_left": "top-left", "top_center": "top-centre", "top_right": "top-right",
              "bottom_left": "bottom-left", "bottom_center": "bottom-centre",
              "bottom_right": "bottom-right", "margin_left": "margin-left",
              "margin_right": "margin-right"}
AB_TYPE = {"main_entry": "mainEntry", "filing_heading": "filingHeading",
           "cross_reference": "crossReference"}


def layout(inner: str, ind: str) -> str:
    """Lay a region's content out as the card is: one XML line per card line.

    The newline and indent after each <lb/> (and around the region's content)
    are layout only. The <lb/> records the break and <space/> the card's own
    indent, so readers and the renderer ignore this whitespace, as TEI's
    whitespace conventions allow."""
    return f"\n{ind}  " + inner.replace("<lb/>", f"<lb/>\n{ind}  ") + f"\n{ind}"


def region_xml(r: dict, ctx: Ctx, ind: str) -> str:
    role = r.get("role", "other")
    # <fw> and <stamp> take phrase content only; <ab> takes paragraph content
    where = ctx.at("phrase" if role in FW_ROLES or role == "stamp" else "para")
    inner = "".join(seg_xml(s, where) for s in r.get("segments", []))
    place = PLACE_ATTR.get(r.get("place", "inline"), "")
    if role in FW_ROLES:
        return (f'{ind}<fw type="{FW_ROLES[role]}"'
                f'{f" place={chr(34)}{place}{chr(34)}" if place else ""}>'
                f"{layout(inner, ind)}</fw>")
    rend = []
    if r.get("indent"):
        rend.append(f"indent-{int(r['indent'])}")
    if r.get("same_line"):
        rend.append("run-in")
    if place:
        rend.append(place)
    sub = r.get("subtype", "none")
    sub_attr = f' subtype="{qa(sub)}"' if sub not in ("none", "") else ""
    rend_attr = f' rend="{" ".join(rend)}"' if rend else ""
    if role == "stamp":
        inner = f"<stamp>{inner}</stamp>"
    if role == "annotation":
        inner = f'<add hand="#hand-ms">{inner}</add>'
    return f'{ind}<ab type="{AB_TYPE.get(role, role)}"{sub_attr}{rend_attr}>{layout(inner, ind)}</ab>'


# --- the derived description -------------------------------------------------------

def _walk(segs):
    for s in segs:
        yield s
        for p in s.get("parts") or []:
            yield p


def _first(regions, roles, types, pred=lambda s: True):
    for r in regions:
        if r.get("role") in roles:
            for s in _walk(r.get("segments", [])):
                if s.get("type") in types and pred(s):
                    return s
    return None


def describe(card: dict, ctx: Ctx, ind: str) -> str:
    regions = card.get("regions", [])
    func = card.get("card_function", "bibliographic")
    item = card.get("item_type", "none")
    if card.get("is_blank") or func in ("cross_reference", "guide") or item == "none":
        return ""
    d = Ctx(ctx.card_id, ctx.auth, lineation=False)
    P, B, H = d.at("para"), d.at("bibl"), d.at("phrase")
    head = ("main_entry",)
    body = ("main_entry", "body")
    # The author is a name the card marks as author (an attribution in
    # brackets counts), else the main-entry heading.
    author = (_first(regions, body, ("persName", "orgName"),
                     lambda s: attrs(s).get("role") in ("author", "attributed_author"))
              or _first(regions, head, ("persName", "orgName")))
    title = _first(regions, body, ("title",), lambda s: attrs(s).get("level", "m") in ("m", "u", "j"))
    edition = _first(regions, body, ("edition",))
    extent = [s for r in regions if r.get("role") in body for s in _walk(r["segments"])
              if s.get("type") in ("extent", "dimensions")]
    series = _first(regions, body, ("series",))
    imprint = _first(regions, body, ("imprint",))

    def x(seg, c=P):  # one segment as description content, without lineation
        return seg_xml(seg, c).strip()

    def plain(seg):
        return text_xml(seg.get("text", ""), lineation=False).strip()

    i2, i3, i4 = ind + "  ", ind + "    ", ind + "      "
    notes, related = [], []
    for r in regions:
        role = r.get("role")
        if role == "note":
            notes.append(f'{i3}<note type="{qa(r.get("subtype") or "general")}">'
                         + "".join(seg_xml(s, P) for s in r["segments"]).strip() + "</note>")
        elif role == "copies":
            notes.append(_copies(r, P, i3))
        elif role == "holdings":
            codes = [plain(s) for s in _walk(r["segments"]) if s.get("type") == "holdingsCode"]
            if codes:
                notes.append(f'{i3}<note type="holdings">' + ", ".join(
                    f'<abbr type="holdingsCode">{c}</abbr>' for c in codes) + "</note>")
        for s in _walk(r.get("segments", [])):
            if s.get("type") == "ref" and attrs(s).get("role") in (
                    "with", "in_case_with", "bound_with", "inserted_in", "laid_in"):
                inner = "".join(seg_xml(p, B) for p in s.get("parts") or []).strip() or plain(s)
                related.append((attrs(s)["role"], inner))

    if item in MS_TYPES:
        return _msdesc(card, regions, author, title, extent, notes, related, P, H, ind)

    m = [f"{i3}<monogr>"]
    if author is not None:
        m.append(f"{i4}<author>{x(author, H)}</author>")
    m.append(f'{i4}<title level="m">{_title_inner(title, P)}</title>'
             if title is not None else f'{i4}<title type="none"/>')
    if edition is not None:
        m.append(f"{i4}<edition>{plain(edition)}</edition>")
    imp = [f"{i4}<imprint>"]
    if imprint is not None:
        for p in imprint.get("parts") or []:
            if p.get("type") in ("pubPlace", "publisher", "date"):
                imp.append(f"{i4}  {x(p, B)}")
            elif p.get("type") in ("persName", "orgName") and attrs(p).get("role") == "publisher":
                # a firm or person named as publisher inside the imprint
                imp.append(f"{i4}  <publisher>{x(p, H)}</publisher>")
    else:
        for s in (_first(regions, body, ("pubPlace",)), _first(regions, body, ("publisher",)),
                  _first(regions, body, ("date",))):
            if s is not None:
                imp.append(f"{i4}  {x(s, B)}")
    if len(imp) == 1:
        imp.append(f"{i4}  <date/>")
    imp.append(f"{i4}</imprint>")
    m += imp
    for e in extent:
        m.append(f"{i4}<extent>{x(e, H)}</extent>")
    m.append(f"{i3}</monogr>")
    if series is not None:
        st = next((p for p in series.get("parts") or [] if p.get("type") == "title"), None)
        m.append(f'{i3}<series><title level="s">'
                 f"{_title_inner(st, P) if st is not None else plain(series).strip(' ()')}"
                 f"</title></series>")
    m += notes
    m += [f'{i3}<relatedItem type="{qa(kind)}">\n{i4}<bibl>{inner}</bibl>\n{i3}</relatedItem>'
          for kind, inner in related]
    return (f'{ind}<listBibl type="description">\n{i2}<biblStruct type="{qa(item)}">\n'
            + "\n".join(m) + f"\n{i2}</biblStruct>\n{ind}</listBibl>")


def _title_inner(title, c):
    parts = title.get("parts") or []
    if parts:
        return "".join(seg_xml(p, c) for p in parts).strip()
    return text_xml(title.get("text", ""), lineation=False).strip()


def _copies(r, c, ind):
    """'Two copies: 1. ... 2. ...' -> a list with one item per copyNumber."""
    head, items, cur = [], [], None
    for s in r.get("segments", []):
        if s.get("type") == "copyNumber":
            n = attrs(s).get("n") or re.sub(r"\D", "", s.get("text", ""))
            cur = [n, []]
            items.append(cur)
        elif cur is None:
            head.append(s)
        else:
            cur[1].append(s)
    lead = "".join(seg_xml(s, c) for s in head).strip()
    if not items:
        return f'{ind}<note type="copies">{lead}</note>'
    lines = [f'{ind}<note type="copies" n="{len(items)}">', f'{ind}  <list type="copies">']
    if lead:
        lines.append(f"{ind}    <head>{lead}</head>")
    for n, segs in items:
        val = f' n="{qa(n)}"' if n else ""
        lines.append(f"{ind}    <item{val}>" + "".join(seg_xml(s, c) for s in segs).strip() + "</item>")
    lines += [f"{ind}  </list>", f"{ind}</note>"]
    return "\n".join(lines)


def _msdesc(card, regions, author, title, extent, notes, related, P, H, ind):
    i2, i3, i4, i5 = ind + "  ", ind + "    ", ind + "      ", ind + "        "
    body = ("main_entry", "body")
    doc = _first(regions, body, ("docType",))
    recip = _first(regions, body, ("persName", "orgName"), lambda s: attrs(s).get("role") == "recipient")
    date = _first(regions, ("body",), ("date",))
    place = _first(regions, ("body",), ("placeName",))
    it = [f"{i4}<msItem>"]
    if author is not None:
        it.append(f"{i5}<author>{seg_xml(author, H).strip()}</author>")
    if title is not None:
        it.append(f"{i5}<title>{_title_inner(title, P)}</title>")
    else:
        label = attrs(doc).get("expan") if doc is not None else ""
        label = label or (text_xml(doc.get("text", ""), False).strip() if doc is not None
                          else card.get("item_type", "manuscript"))
        to = f" to {esc(attrs(recip).get('key') or recip.get('text', ''))}" if recip is not None else ""
        it.append(f'{i5}<title type="supplied">{esc(label)}{to}</title>')
    if date is not None:
        it.append(f'{i5}<note type="date">{seg_xml(date, P).strip()}</note>')
    if place is not None:
        it.append(f'{i5}<note type="place">{seg_xml(place, P).strip()}</note>')
    prov = [n for n in notes if 'type="provenance"' in n or 'type="inscription"' in n]
    for n in notes:
        if n not in prov:
            it.append("\n".join(i5 + line[len(i3):] if line.startswith(i3) else line
                                for line in n.split("\n")))
    for kind, inner in related:
        it.append(f'{i5}<note type="{qa(kind)}"><bibl>{inner}</bibl></note>')
    it.append(f"{i4}</msItem>")
    out = [f'{ind}<listBibl type="description">',
           f'{i2}<msDesc type="{qa(card.get("item_type"))}">',
           f"{i3}<msIdentifier>",
           f"{i4}<institution>New York Public Library</institution>",
           f"{i4}<collection>Henry W. and Albert A. Berg Collection of English and American Literature</collection>",
           f"{i3}</msIdentifier>",
           f"{i3}<msContents>", *it, f"{i3}</msContents>"]
    if extent:
        out.append(f"{i3}<physDesc>\n{i4}<p>"
                   + " ".join(seg_xml(e, P).strip() for e in extent) + f"</p>\n{i3}</physDesc>")
    if prov:
        body_ = " ".join(re.sub(r"^\s*<note[^>]*>|</note>\s*$", "", p.strip()) for p in prov)
        out.append(f"{i3}<history>\n{i4}<provenance>{body_}</provenance>\n{i3}</history>")
    out += [f"{i2}</msDesc>", f"{ind}</listBibl>"]
    return "\n".join(out)
