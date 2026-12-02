"""Barcode scanning, all in this module (plus static/scan.js, templates/scan.html and _scan_ui.html, the vendored decoder in static/vendor/zxing).

A type switches it on with ``"scan_fields": ["barcodes", "catalog_no"]`` in its definition: the text fields whose values are compared with
scanned codes (the first one also receives the codes on a new record). A field may hold several codes separated by commas, semicolons or
new lines. Matching ignores case, spaces, dots, hyphens and slashes, and the leading zeros of long digit strings, so the UPC-A, EAN-13 and
14-digit GTIN forms of one product are the same key, and "0030 073.495" equals "0030073495". A catalog number that ends with the pack
size, as Sigma-Aldrich (Merck) prints it ("A8626-1G", "P4333-100ML"), is read as its product number ("A8626"): a scan then finds the
entry whatever size the package is, and the product number is what goes into a record (``pack``).

The browser decodes the camera image (the picture never leaves the device) and opens ``/scan?c=<text>``. ``keys`` turns each decoded string
into what identifies the *product*: a GS1 code also holds a lot and an expiry date, of which only the GTIN and the product identifiers are
kept; a GS1 code with only a lot or a serial names no product; of an HIBC code the product number is kept, and of a label that
holds the reference and the lot in one barcode ("R3189S 1033921025122712") the reference. ``candidates`` sorts the codes
of one label into product codes, lots (also a plain code equal to the lot of a GS1 code beside it), long internal codes and the ones only
the person can tell apart, and ticks only what may name the product. For an existing entry, its own fields settle the rest
(``known_codes``): a code it holds as a REF is the product, one in a lot field the lot, and once a label code is found on the entry, the
codes it lacks are taken for lots (a new package shares the product codes, not the lot). One record carrying a code opens at once; otherwise the page lists the matches, or offers to add the product with the code filled in
or to add the code to an existing entry (``/scan/link``: choose the entry, tick the codes to keep, save; lot numbers start unticked).
Both are offered also when no code looks like a product code: the new form then starts without one.
A USB reader that types the code into the home search and presses Enter works the same way (``active``).
"""
import re
from urllib.parse import quote

from fastapi import HTTPException, Query
from fastapi.responses import HTMLResponse, RedirectResponse
from starlette.requests import Request

from shelfblazer import ids
from shelfblazer.errors import ValidationError

SEPARATORS = re.compile(r"[,;\n]+")
GS1_ELEMENT = re.compile(r"\((\d{2,4})\)([^()]*)")                          # "(01)04038917133913(17)250430(10)220590103"
RAW_GTIN = re.compile(r"^01(\d{14})(?=$|\x1d|1[0-7]|2[01]|3\d|9\d|240)")    # the same without brackets: 01 + GTIN + the next element
PRODUCT_ELEMENTS = ("01", "240", "91")      # GTIN, additional product identification, company-internal (some suppliers: the catalog number;
                                            # read only without a GTIN: beside one it is a production number, as on Sarstedt labels)
PACKAGE_ELEMENTS = {"10", "11", "13", "15", "16", "17", "21"}               # lot, dates, serial: they change with every package
HIBC_PRIMARY = re.compile(r"^\+([A-Z][A-Z0-9]{3})([A-Z0-9]{1,18})(\d)(?:/.*|.)$")   # "+" labeler, product number, unit; check character or "/" lot
REF_AND_LOT = re.compile(r"^([A-Z]\d{4}[A-Z]{1,2})[\s\x1d]+(\d{12,20})$")   # one barcode holding both, as New England Biolabs prints it
LONG = 20                                   # longer codes are internal numbers (Starlab, Eppendorf "9091020115..."), not a REF
LOT_FIELD = re.compile(r"\b(lot|batch)", re.I)                             # a field that holds lot numbers, by its key or label
UNSURE = "a REF or a lot number? Check against the box"
PACK = re.compile(r"^([A-Z0-9]*\d[A-Z0-9]*)-(\d+(?:[.,]\d+)?(?:X\d+(?:[.,]\d+)?)?(?:UG|MG|G|KG|UL|ML|L|EA|KU|MU|U|VL|PAK|PC|CS|RXN))(?:-[A-Z])?$")
MIN_KEY = 4                                 # shorter codes ("1") say nothing
MAX_CODES = 20
MAX_LENGTH = 300                            # per code; a product code is far shorter


# ---------------------------------------------------------------- the codes
def norm(code):
    """The comparison form of a code (see the module text)."""
    s = re.sub(r"[\s.\-/_]+", "", str(code)).casefold()
    return s.lstrip("0") if s.isdigit() and len(s) >= 8 else s


def pack(code):
    """(product number, pack size) of a catalog number that ends with the pack size ("A8626-1G" -> ("A8626", "1G")), else None."""
    m = PACK.match(re.sub(r"\s+", "", str(code or "")).upper())
    return (m.group(1), m.group(2)) if m and len(m.group(1)) >= MIN_KEY else None


def product(code):
    """The code without its pack size, when it has one ("A8626-1G" -> "A8626"); else the code itself."""
    p = pack(code)
    return p[0] if p else code


def match_keys(value):
    """The normalised keys a code carried by a record is found by: itself and, for "A8626-1G", its product number."""
    return {norm(value), norm(product(value))}


def gs1(text):
    """The elements of a GS1 code shown with brackets, {AI: value}."""
    return dict(GS1_ELEMENT.findall(text))


def product_elements(found):
    """The AIs of a GS1 code that name the product (see PRODUCT_ELEMENTS)."""
    return [a for a in PRODUCT_ELEMENTS if found.get(a) and not (a == "91" and found.get("01"))]


def package_only(found):
    """A GS1 code that holds only a lot, dates or a serial (Starlab, Eppendorf: "(10)000000000000P142476I(21)0000000000")."""
    return bool(found) and all(a in PACKAGE_ELEMENTS for a in found)


def gs1_lot(found):
    """The lot of a GS1 code, without the zeros some suppliers pad it with."""
    v = (found.get("10") or "").strip()
    return v.lstrip("0") or v


def hibc_product(text):
    """The product number of an HIBC code (Greiner "+EGBD6550909/$$...": 655090), else None."""
    m = HIBC_PRIMARY.match(text)
    return m.group(2) if m and len(m.group(2)) >= MIN_KEY else None


def keys(text):
    """What a scanned string says about the product, best first: the GTIN (and product identifiers) of a GS1 code, the product number of
    an HIBC code, else the code itself, without a pack size. A GS1 code with only a lot, dates or a serial says nothing about the product.
    A string a decoder wrongly shows in GS1 brackets, such as Integra's plain part number 3717 as "(37)17", is read back as plain text."""
    text = (text or "").strip()
    if not text:
        return []
    if m := REF_AND_LOT.match(text):
        return [m.group(1)]
    if "(" in text:
        found = gs1(text)
        if product_elements(found):
            return [product(found[a]) for a in product_elements(found)]
        if package_only(found):
            return []
        return [product(re.sub(r"[()]", "", text))]
    m = RAW_GTIN.match(text)
    if m:
        return [m.group(1)]
    return [hibc_product(text) or product(text)]


def lots(codes):
    """The normalised lot numbers that the GS1 codes among ``codes`` name: a plain code equal to one of them is that lot, printed again."""
    return {norm(gs1_lot(f)) for f in (gs1(str(c)) for c in list(codes)[:MAX_CODES] if "(" in str(c)) if gs1_lot(f)}


def wanted(codes):
    """The normalised keys to look for: everything ``keys`` finds, plus the raw strings."""
    out = set()
    for c in list(codes)[:MAX_CODES]:
        for k in keys(c) + [str(c).strip()]:
            n = norm(k)
            if len(n) >= MIN_KEY:
                out.add(n)
    return out


def prefill(codes):
    """The text for a new record's first scan field: the codes of ``candidates`` that may name the product (not the lots, not the long
    internal codes), once each, comma separated."""
    return ", ".join(x["code"] for x in candidates(codes) if x["kind"] in ("product", "unsure"))[:500]


def check_digit_ok(digits):
    """The GS1 check digit (last digit) of an EAN-8, UPC-A, EAN-13 or GTIN-14 is right."""
    body, check = digits[:-1], int(digits[-1])
    total = sum(int(d) * (3 if i % 2 == 0 else 1) for i, d in enumerate(reversed(body)))
    return (10 - total % 10) % 10 == check


def classify(text):
    """[(code, is_product, what)] for one scanned string, as static/scan.js does for the field Scan buttons: which codes say what the
    product is, which are lot numbers, which may be either. Used to pre-tick the codes to keep."""
    t = (text or "").strip()
    if not t:
        return []
    if m := REF_AND_LOT.match(t):
        return [(m.group(1), True, "product number; the lot printed with it is left out"),
                (m.group(2), False, "lot number: it changes with every package")]
    if "(" in t:
        found = gs1(t)
        out = [(found[a], True, "product code (GTIN), from a GS1 code") if a == "01" else
               (product(found[a]), True, "product number, from a GS1 code" + (f"; pack size {pack(found[a])[1]} left out" if pack(found[a]) else ""))
               for a in product_elements(found)]
        if out:
            return out
        if package_only(found):
            return [(gs1_lot(found) or re.sub(r"[()]", "", t), False, "lot number, from a GS1 code: it changes with every package")]
        t = re.sub(r"[()]", "", t)
    m = RAW_GTIN.match(t)
    if m:
        return [(m.group(1), True, "product code (GTIN), from a GS1 code; lot and date left out")]
    if re.fullmatch(r"\d{8}|\d{12,14}", t) and check_digit_ok(t):
        return [(t, True, "product code (EAN / UPC / GTIN)")]
    p = pack(t)
    if p:
        return [(p[0], True, f"product number; pack size {p[1]} left out, so that a package of another size finds this entry too")]
    if t.startswith("+$"):
        return [(t, False, "lot or serial number (HIBC)")]
    h = hibc_product(t)
    if h:
        return [(h, True, "product number, from an HIBC code" + ("; lot and date left out" if "/" in t else ""))]
    if re.match(r"\+[A-Z]\d{3}", t):
        return [(t, True, "product code (HIBC)")]
    return [(t, False, UNSURE)]


def known_codes(rec, schema):
    """{normalised code: (kind, field label)} for what an entry already holds in its text fields (other than the name): codes in a field
    named lot or batch are lots, codes elsewhere (the scan fields, a catalog or seller ref.) name the product. Several codes in one field
    are separated as in the scan fields; "A8626-1G" also stands for "A8626"."""
    out = {}
    for f in schema.get("fields", []):
        v = rec["fields"].get(f.get("key"))
        if f.get("key") == "name" or f.get("type", "text") != "text" or not isinstance(v, str):
            continue
        label = f.get("label") or f["key"]
        kind = "lot" if LOT_FIELD.search(f["key"]) or LOT_FIELD.search(label) else "product"
        for part in (p.strip() for p in SEPARATORS.split(v)):
            for k in match_keys(part) if len(norm(part)) >= MIN_KEY else ():
                out.setdefault(k, (kind, label))
    return out


def candidates(codes, known=None):
    """The codes a scan offers to add to a record, once each, as dicts (code, product, what, keep): with any product code among them,
    only the product codes are ticked; otherwise the ones that may be the REF are (the person checks them against the box). Lot numbers
    and long codes are never ticked. A code read both plain and as the product element of a GS1 code is a product code; a plain code
    equal to the lot in a GS1 code is that lot. ``kind``: product, unsure, lot or long.

    ``known`` (from ``known_codes``) is what the entry the codes are for already holds. A code equal to one of its values is what that
    field says (a REF or a lot). Once a code of the label is found on the entry as a product code, the codes the person could not tell
    apart and that the entry does not carry are taken for lots: a second package shares its product codes with the first, not its lot."""
    items, lot = {}, lots(codes)
    for c in list(codes)[:MAX_CODES]:
        for code, is_product, what in classify(c):
            n = norm(code)
            if len(n) < MIN_KEY:
                continue
            if n not in items:
                items[n] = dict(code=code[:MAX_LENGTH], product=is_product, what=what)
            elif is_product and not items[n]["product"]:
                items[n].update(product=True, what=what)
    for n, x in items.items():
        x["kind"] = "product" if x["product"] else "unsure" if x["what"] == UNSURE else "lot"
        if x["kind"] == "unsure" and n in lot:
            x.update(kind="lot", what="lot number: the same as in the other code on this label")
        elif x["kind"] == "unsure" and len(n) > LONG:
            x.update(kind="long", what="a long code, rarely the REF; check against the box")
    known = known or {}
    for n, x in items.items():
        if n in known:
            kind, label = known[n]
            if kind == "lot":
                x.update(kind="lot", product=False, what=f"lot number: in the entry's {label}")
            elif x["kind"] != "product":
                x.update(kind="product", product=True, what=f"the entry's {label}")
    if any(n in known and x["kind"] == "product" for n, x in items.items()):
        for n, x in items.items():
            if x["kind"] == "unsure" and n not in known:
                x.update(kind="lot", what="probably the lot: the entry does not carry it, but carries another code of this label")
    out = list(items.values())
    any_product = any(x["kind"] == "product" for x in out)
    for x in out:
        x["keep"] = x["kind"] == "product" or (x["kind"] == "unsure" and not any_product)
    return out


def merged(current, new):
    """The text of a scan field with the new codes appended (comma separated), leaving out the ones it already carries. A product number
    replaces the codes that are it with a pack size ("A8626" replaces "A8626-1G"), which would not find a package of another size."""
    have = [p.strip() for p in SEPARATORS.split(current or "") if p.strip()]
    plain = {norm(c) for c in new if c.strip() and not pack(c)}
    have = [p for p in have if not (pack(p) and norm(product(p)) in plain)]
    known = {norm(p) for p in have}
    for c in new:
        if c.strip() and norm(c) not in known:
            have.append(c.strip())
            known.add(norm(c))
    return ", ".join(have)


def replaced(current, new):
    """The codes of ``current`` that ``merged`` drops for ``new``."""
    after = {norm(p) for p in SEPARATORS.split(merged(current, new)) if p.strip()}
    return [p.strip() for p in SEPARATORS.split(current or "") if p.strip() and norm(p) not in after]


# ---------------------------------------------------------------- the records
def types(store, viewer):
    """(slug, name) of the types this person can read that are set up for scanning."""
    readable = store.readable_types(viewer)
    return [(s, sch["name"]) for s, sch in store.schemas.items() if s in readable and sch.get("scan_fields")]


def values(rec, schema):
    """The codes a record carries in its type's scan fields."""
    fields = schema.get("scan_fields")
    out = []
    for key in fields if isinstance(fields, list) else []:
        v = rec["fields"].get(key)
        if isinstance(v, str):
            out += [p.strip() for p in SEPARATORS.split(v) if p.strip()]
    return out


def find(store, viewer, codes):
    """The records this viewer may see that carry one of the scanned codes: active ones first, then by type and number."""
    want = wanted(codes)
    if not want:
        return []
    hits = [r for r in store.visible_records(viewer).values() if any(match_keys(v) & want for v in values(r, store.schemas[r["type"]]))]
    return sorted(hits, key=lambda r: (r["archived"], r["type"], ids.sort_key(r)))


def active(store, viewer, codes):
    """Like ``find`` without the archived records: what decides whether a scan opens a record at once (an archived duplicate does not hide the one in use)."""
    return [r for r in find(store, viewer, codes) if not r["archived"]]


def prefilled(schema, code):
    """The values for a new record's form when it is opened from a scan (``?code=``): the code in the type's first scan field."""
    fields = schema.get("scan_fields")
    return {fields[0]: code[:500]} if code and isinstance(fields, list) and fields else {}


# ---------------------------------------------------------------- the page
def register(app, c):
    store = c.store

    @app.get("/scan", response_class=HTMLResponse)
    async def scan_result(request: Request, codes: list[str] = Query(default=[], alias="c")):
        user = c.need_user(request)
        codes = [x.strip()[:MAX_LENGTH] for x in codes[:MAX_CODES] if x.strip()]
        hits = find(store, user, codes)
        opens = [h for h in hits if not h["archived"]]
        if len(opens) == 1:
            return RedirectResponse(f"/r/{opens[0]['id']}", 303)
        scannable = types(store, user)
        add = [(s, n) for s, n in scannable if store.can_create(user, s)]
        return c.render(request, "scan.html", codes=codes, hits=hits, add=add, prefill=prefill(codes), usable=bool(candidates(codes)),
                        types=len(scannable),
                        link_types=",".join(s for s, _ in scannable))

    def link_target(user, rid):
        """The record a code is to be added to, or an explanation why it cannot be (shown on the page)."""
        rec = store.readable(user, store.resolve((rid or "").strip(), user["uid"]))
        if not rec:
            return None, f"There is no entry {rid.strip()}." if (rid or "").strip() else "Choose an entry first."
        fields = store.schemas[rec["type"]].get("scan_fields")
        if not (isinstance(fields, list) and fields):
            return rec, f"{rec['id']} is a {store.schemas[rec['type']]['name'].lower()}, which has no barcode field."
        if not store.can_edit(user, rec):
            return rec, c.edit_refusal(rec) + " Ask them to add the code."
        return rec, None

    @app.get("/scan/link", response_class=HTMLResponse)
    async def scan_link(request: Request, rid: str = "", codes: list[str] = Query(default=[], alias="c")):
        """Second step of "add this code to an existing entry": the chosen record, the codes to add (lot numbers unticked), Save."""
        user = c.need_user(request)
        codes = [x.strip()[:MAX_LENGTH] for x in codes[:MAX_CODES] if x.strip()]
        rec, refusal = link_target(user, rid)
        field = (store.schemas[rec["type"]].get("scan_fields") or [None])[0] if rec and not refusal else None
        have = {norm(v) for v in values(rec, store.schemas[rec["type"]])} if field else set()
        known = known_codes(rec, store.schemas[rec["type"]]) if field else {}
        items = [dict(x, present=norm(x["code"]) in have) for x in candidates(codes, known)]
        label = field and next((f["label"] for f in store.schemas[rec["type"]]["fields"] if f["key"] == field), field)
        return c.render(request, "scan_link.html", codes=codes, rid=rid, rec=rec, refusal=refusal, items=items, field_label=label,
                        back="/scan?" + "&".join("c=" + quote(x, safe="") for x in codes))

    @app.post("/scan/link")
    async def scan_link_save(request: Request):
        user = c.need_user(request)
        form = await request.form()
        c.check_csrf(request, form)
        rec, refusal = link_target(user, str(form.get("rid", "")))
        if refusal or not rec:
            raise HTTPException(403 if rec else 404, refusal or "no such entry")
        add = [str(x).strip()[:MAX_LENGTH] for x in form.getlist("code")[:MAX_CODES] if str(x).strip()]
        if not add:
            c.flash(request, "No code was ticked: nothing was added.", "error")
            return RedirectResponse(f"/r/{rec['id']}", 303)
        field = store.schemas[rec["type"]]["scan_fields"][0]
        current = rec["fields"].get(field) if isinstance(rec["fields"].get(field), str) else ""
        new, gone = merged(current, add), replaced(current, add)
        noun = "barcode" if len(add) == 1 else "barcodes"
        try:
            changed = store.set_field(rec["id"], user, field, new, f"{rec['id']}: {noun} added from a scan by {user['uid']}")
        except ValidationError as e:
            raise HTTPException(400, "; ".join(f"{k}: {v}" for k, v in e.errors.items()))
        c.flash(request, f"{noun.capitalize()} {', '.join(add)} added to {rec['id']}" + (f", in place of {', '.join(gone)}." if gone else ".") if changed else f"{rec['id']} already carries {'this code' if len(add) == 1 else 'these codes'}.")
        return RedirectResponse(f"/r/{rec['id']}", 303)
