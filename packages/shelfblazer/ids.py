"""Record IDs: the one place that knows what an ID looks like.

An ID is a type's two-letter prefix, a hyphen and a number without zero padding: ``PL-142`` (design D5). A record in a person's
collection has a ``P`` before its number, ``ST-P17``, and each person counts their own: Alice's ``ST-P1`` and Bob's ``ST-P1`` are
different records (design section 17.2). What stays unique is the ID together with its owner, so the key of a personal record, the one
its file, its links and its address use, carries the owner's user ID: ``ST-P17~U7F3K2QA``. People see and type the short form
(``ST-P17``; ``ST-P17[Alice]`` when it is someone else's): a short personal ID means "in the collection of the person it is read for"
(``qualify``). Whether a record is personal is read from its ID, never stored apart. Everything that reads or writes IDs (the store,
links in notes, the activity list, renaming a prefix, the pages and the browser's record picker) uses this module, so a change to the
ID grammar is made here once.
"""
import re
from typing import NamedTuple

_OWNER = r"[A-Za-z0-9]{3,16}"                          # a user ID (U7F3K2QA); loose so that test accounts with plain names work too
PATTERN = rf"[A-Z]{{2}}-(?:P\d+(?:~{_OWNER})?|\d+)"       # an ID, no groups, not anchored
_BODY = rf"([A-Z]{{2}})-(P)?(\d+)(?(2)(?:~({_OWNER}))?)"   # an owner only after a P: a lab ID never has one
FULL = re.compile(rf"^{_BODY}$")                       # a whole string that is an ID; groups: prefix, "P" or None, number, owner or None
IN_TEXT = re.compile(rf"(?<![A-Za-z0-9_]){_BODY}\b")   # IDs inside text; same groups
JS_FULL = rf"^[A-Z]{{2}}-(P\d+(~{_OWNER})?|\d+)$"       # FULL for the browser (static/picker.js reads it from the page)


class RecordId(NamedTuple):
    prefix: str
    number: int
    personal: bool = False
    owner: str = None                                  # only in the key of a personal record


def parse(text):
    """The parts of an ID, ignoring surrounding spaces and the case of its prefix; None for anything else."""
    head, tilde, owner = (text or "").strip().partition("~")
    m = FULL.match(head.upper() + (tilde + owner if tilde else ""))
    return RecordId(m.group(1), int(m.group(3)), m.group(2) == "P", m.group(4)) if m else None


class IdSpan(NamedTuple):
    """One item of an ID list: the numbers ``low`` to ``high``; ``prefix`` and ``personal`` only when the item was written as a full ID."""
    prefix: str
    personal: bool
    low: int
    high: int


_SPAN = re.compile(r"^(?:([A-Z]{2})-(P)?)?(\d+)(?:(?:\.\.|-)(?:(?:([A-Z]{2})-)?(P)?)(\d+))?$")
MAX_SPANS = 200


def parse_list(text):
    """The items of a list of IDs typed in a search box, or None when ``text`` is not one (then it is an ordinary search).

    Items are separated by commas or spaces. An item is a number (``12``), a full ID (``ST-12``, ``ST-P3``) or a range of either, written
    with ``..`` or ``-`` (``3-5``, ``3..5``, ``ST-3..ST-5``, ``ST-3..5``, ``ST-3-5``). It is a list only with at least two items or a range:
    a single number or ID stays an ordinary search. Bare numbers are read in the list's own type and collection."""
    items = [t for t in re.split(r"[\s,;]+", (text or "").strip().upper()) if t]
    if not items or len(items) > MAX_SPANS:
        return None
    spans, ranged = [], False
    for item in items:
        m = _SPAN.match(item)
        if not m:
            return None
        prefix, p, low, prefix2, p2, high = m.groups()
        if high is not None:
            if (prefix2 and prefix2 != prefix) or (p2 and not p) or (prefix2 and bool(p2) != bool(p)) or (prefix2 and not prefix):
                return None                                    # the two ends must name the same kind of ID: ST-3..ST-5, not ST-3..PL-5
            ranged = True
        low = int(low)
        high = int(high) if high is not None else low
        spans.append(IdSpan(prefix, p == "P", min(low, high), max(low, high)))
    return spans if ranged or len(spans) > 1 else None


def in_spans(rid, spans, prefixes):
    """Whether the ID ``rid`` is one of ``spans`` (from ``parse_list``). ``prefixes``: the prefixes that name the list's type (its prefix
    and former ones); an item written as a full ID must use one of them and name the same collection (lab or personal)."""
    r = parse(rid)
    if not r:
        return False
    return any(s.low <= r.number <= s.high and (s.prefix is None or (s.prefix in prefixes and s.personal == r.personal)) for s in spans)


def make(prefix, number, personal=False, owner=None):
    """An ID. A personal one with an ``owner`` is a key (``ST-P17~U7F3K2QA``); without, the short form (``ST-P17``)."""
    return f"{prefix}-{'P' if personal else ''}{number}" + (f"~{owner}" if personal and owner else "")


def is_personal(rid):
    """True for the ID of a record in a person's collection (``ST-P17``). Cheap: it runs for every record on every page."""
    return isinstance(rid, str) and len(rid) > 4 and rid[2] == "-" and rid[3] == "P"


def owner_of(rid):
    """The user ID in the key of a personal record, else None (a lab ID, or a short personal ID)."""
    return rid.partition("~")[2] or None if is_personal(rid) and isinstance(rid, str) else None


def short(rid):
    """The ID as people write it: the key without its owner (``ST-P17~U7F3K2QA`` -> ``ST-P17``)."""
    return rid.partition("~")[0] if isinstance(rid, str) else rid


def qualify(rid, owner):
    """The key for an ID read in the context of ``owner``: a short personal ID gets that owner, anything else is returned as it is."""
    return f"{rid}~{owner}" if owner and is_personal(rid) and "~" not in rid else rid


def label(rid, viewer_uid, name):
    """What a person sees for an ID: the short form, with ``[name]`` after it when it is someone else's personal record."""
    owner = owner_of(rid)
    return short(rid) + (f"[{name(owner)}]" if owner and owner != viewer_uid else "")


def prefix_of(rid):
    """The prefix part of an ID-like string (upper case), or None: also for strings that are not valid IDs, such as a folder name."""
    head, sep, _ = str(rid or "").partition("-")
    return head.upper() if sep and head else None


def mentions(prefix):
    """A pattern for the IDs of one prefix inside text, personal ones included (group 1: "P" and the number), for rewriting them."""
    return re.compile(rf"(?<![A-Za-z0-9_]){re.escape(prefix)}-(P?\d+)\b")


def sort_key(rec):
    """The order of records by ID within a type: the lab collection first, then personal records; by number within each (then owner)."""
    n = rec.get("legacy_id")
    return (1 if is_personal(rec.get("id")) else 0, n if isinstance(n, int) else 0, owner_of(rec.get("id")) or "")
