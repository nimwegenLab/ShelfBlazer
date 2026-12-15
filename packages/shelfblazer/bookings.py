"""Booking: people reserve a record of a type that has a ``bookable`` setting (the rules are in perms.py; design section 21).

A booking runs from a start to an end, both on a quarter of an hour, in the lab's wall-clock time (``SHELFBLAZER_TZ``, else the server's).
Nobody can book a time that is taken; back to back is fine. Bookings are files in the data repository, next to ``data/`` and ``config/``::

    bookings/<record ID>/<year-month of the start>.json      a JSON list; one booking per line (see KEYS)

A booking is never deleted: cancelling marks it. A booking that begins in one month and ends in the next stays in the file of its start,
so a reader looks at every file up to the month of the end it asks about (a block may last longer than any booking). Files are read each
time, never cached, so a file edited by hand or by another process is seen at once. A write checks and saves inside the store's write
lock, and is one git commit under the person's name: ``<ID>: book by <user ID>``, ``<ID>: cancel booking by <user ID>``.

Everything here takes ``now`` (the lab's wall-clock time as a naive ``datetime``) so a test never depends on the clock; it defaults to
``lab_now()``. Times are given as ``datetime`` or as text like ``2026-12-14T10:00``. No web code, and nothing says what kind of item a
type holds: the type's ``bookable`` setting is all that matters.
"""
import datetime as dt, json, os, re, secrets
from zoneinfo import ZoneInfo

from . import ids, perms
from .errors import Conflict, Forbidden, NotFound, StoreError, ValidationError
from .recordfile import write_text

STEP = 15                              # minutes: the time step, fixed
FOLDER = "bookings"
NOTE_MAX = 200                         # characters
KEYS = ("id", "start", "end", "by", "note", "block", "created_at", "cancelled_at", "cancelled_by")
TIME_FORMAT = "%Y-%m-%dT%H:%M"
_TIME = re.compile(r"^(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2})(?::(\d{2}))?$")
_MONTH_FILE = re.compile(r"^\d{4}-\d{2}\.json$")


# ---------------------------------------------------------------------------------------------- the lab's time
def lab_timezone():
    """The time zone of the lab: the zone named by the setting ``SHELFBLAZER_TZ`` (``Europe/Zurich``), or None for the server's own time.
    A name that is no time zone stops with a sentence, so a typo is found at the start and not by people booking at the wrong hour."""
    name = os.environ.get("SHELFBLAZER_TZ", "").strip()
    if not name:
        return None
    try:
        return ZoneInfo(name)
    except (KeyError, ValueError, OSError):
        raise StoreError(f"SHELFBLAZER_TZ is '{name}', which is not a time zone name (for example Europe/Zurich)") from None


def lab_now():
    """The lab's wall-clock time now, to the second, without a time zone: the same kind of time the booking files hold. On the night the
    clocks change, a length can be off by an hour: times are the wall clock, and no more."""
    return dt.datetime.now(lab_timezone()).replace(tzinfo=None, microsecond=0)


def current_step(t):
    """The 15-minute step a time falls in (09:07 is in the step 09:00)."""
    return t.replace(minute=t.minute - t.minute % STEP, second=0, microsecond=0)


def _time(value, field, whole_steps=True):
    """A ``datetime`` from a ``datetime`` or from text like ``2026-12-14T10:00`` (a space instead of the T, seconds, are fine). With
    ``whole_steps`` it must be on a quarter of an hour. A problem is a ValidationError for ``field``."""
    if isinstance(value, dt.datetime):
        t = value
    else:
        m = _TIME.match(str(value).strip()) if value is not None else None
        try:
            t = dt.datetime.strptime(f"{m.group(1)}T{m.group(2)}:{m.group(3) or '00'}", "%Y-%m-%dT%H:%M:%S") if m else None
        except ValueError:
            t = None
        if t is None:
            raise ValidationError({field: "give a date and a time, like 2026-12-14 10:00"})
    if t.tzinfo is not None:
        raise ValidationError({field: "give the lab's time without a time zone"})
    if whole_steps and (t.minute % STEP or t.second or t.microsecond):
        raise ValidationError({field: "use a time on the quarter hour: :00, :15, :30 or :45"})
    return t.replace(second=0, microsecond=0)


def fmt(t):
    return t.strftime(TIME_FORMAT)


def plural(n, word):
    return f"{n} {word}" + ("" if n == 1 else "s")


def length_words(delta):
    """A length of time in plain words: "24 hours", "24 hours and 15 minutes"."""
    minutes = int(delta.total_seconds() // 60)
    hours, rest = divmod(minutes, 60)
    return " and ".join(part for part in (plural(hours, "hour") if hours else "", plural(rest, "minute") if rest else "") if part)


def run_of(own, first, last):
    """The start and end of the run a booking from ``first`` to ``last`` would make with the bookings that touch it (``own`` are the
    spans of the person's other bookings of this record): one that ends where the run starts, or starts where it ends, joins it."""
    joined = True
    while joined:
        joined = False
        for old_first, old_last in own:
            if old_last == first and old_first < first:
                first, joined = old_first, True
            elif old_first == last and old_last > last:
                last, joined = old_last, True
    return first, last


# ---------------------------------------------------------------------------------------------- the files
def _folder(store, rid):
    return os.path.join(store.repo, FOLDER, rid)


def _files(store, rid, last=None):
    """[(month, path)] of the booking files of a record, oldest first; with ``last`` ("2026-12"), up to that month."""
    try:
        names = os.listdir(_folder(store, rid))
    except FileNotFoundError:
        return []
    return [(n[:-5], os.path.join(_folder(store, rid), n)) for n in sorted(names) if _MONTH_FILE.match(n) and (last is None or n[:-5] <= last)]


def _read(path):
    """The bookings in a file, with every key present. A file that cannot be read is an error with its name, never an empty list."""
    try:
        with open(path, encoding="utf-8") as fh:
            items = json.load(fh)
        if not isinstance(items, list) or not all(isinstance(b, dict) for b in items):
            raise ValueError("a list of bookings was expected")
    except (OSError, ValueError) as e:
        raise StoreError(f"{os.path.join(FOLDER, *path.split(os.sep)[-2:])}: the booking file cannot be read ({e})") from None
    return [{**dict.fromkeys(KEYS), **b} for b in items]


def _write(path, items):
    """One booking per line, in order of time, keys in the order of KEYS (extra keys someone added by hand are kept after them)."""
    def line(b):
        return " " + json.dumps({**{k: b.get(k) for k in KEYS}, **{k: v for k, v in b.items() if k not in KEYS}}, ensure_ascii=False)
    write_text(path, "[\n" + ",\n".join(line(b) for b in sorted(items, key=lambda b: (b["start"] or "", b["id"] or ""))) + "\n]\n")


def span(b):
    """(start, end) of a booking, as datetimes."""
    try:
        return dt.datetime.strptime(b["start"], TIME_FORMAT), dt.datetime.strptime(b["end"], TIME_FORMAT)
    except (TypeError, ValueError):
        raise StoreError(f"booking {b.get('id')}: its start and end are not times like 2026-12-14T10:00") from None


def _target(store, actor, rid):
    """(record, type definition) of a record this person sees and that can be booked at all. Anything else does not exist for them:
    a record they may not see, a lab record of a type with no ``bookable`` setting, a personal record."""
    rec = store.readable(actor, rid)
    schema = store.schemas.get(rec["type"]) if rec else None
    if rec is None or not perms.is_bookable(rec, schema):
        raise NotFound(rid)
    return rec, schema


def has_bookings(store, rid):
    """Whether a record has booking files (cancelled bookings stay in them)."""
    return bool(_files(store, rid))


def folders(store, rename):
    """[(source, target)] for the booking folders of records that get new IDs. ``rename(rid)`` returns the new ID or None, as for
    ``maintenance.plan_renames``: a rename of the ID prefix moves the bookings with the record."""
    base = os.path.join(store.repo, FOLDER)
    names = sorted(os.listdir(base)) if os.path.isdir(base) else []
    return [(os.path.join(base, n), os.path.join(base, new)) for n in names if os.path.isdir(os.path.join(base, n)) and (new := rename(n))]


# ---------------------------------------------------------------------------------------------- reading
def list_bookings(store, actor, rid, start, end, include_cancelled=False):
    """The bookings of a record that touch the time from ``start`` to ``end`` (one that ends exactly at ``start`` does not), in order
    of time. Cancelled ones only with ``include_cancelled``. Everyone who sees the record sees who booked it (``by`` is a user ID)."""
    _target(store, actor, rid)
    lo, hi = _time(start, "start", whole_steps=False), _time(end, "end", whole_steps=False)
    found = []
    for _, path in _files(store, rid, last=fmt(hi)[:7]):
        for b in _read(path):
            first, last = span(b)
            if (include_cancelled or not b["cancelled_at"]) and first < hi and lo < last:
                found.append(b)
    return sorted(found, key=lambda b: (b["start"], b["id"]))


def _mine(store, actor):
    """[(record, booking)] of this person's bookings that are not cancelled, over every record they see, in no set order. A block is
    not a booking of the administrator who made it."""
    try:
        rids = sorted(os.listdir(os.path.join(store.repo, FOLDER)))
    except FileNotFoundError:
        return []
    out = []
    for rid in rids:
        try:
            rec, _ = _target(store, actor, rid)
        except NotFound:
            continue
        for _, path in _files(store, rid):
            out += [(rec, b) for b in _read(path) if b["by"] == actor["uid"] and not b["block"] and not b["cancelled_at"]]
    return out


def my_bookings(store, actor, now=None):
    """[(record, booking)] of this person's bookings that have not ended or been cancelled, over every record they see, in order of
    time. A block is not a booking of the administrator who made it."""
    now = now or lab_now()
    return sorted((rb for rb in _mine(store, actor) if span(rb[1])[1] > now), key=lambda rb: (rb[1]["start"], rb[0]["id"], rb[1]["id"]))


def my_calendar(store, actor, start, end):
    """([(record, booking)], ranked) for the calendar of a person's own bookings: those that touch the time from ``start`` to ``end``
    (past ones too), over every record they see, in order of time; and ``ranked``, the IDs of all records they have a booking on
    (whatever the range), sorted, so that each record keeps its place and colour from one week to the next."""
    lo, hi = _time(start, "start", whole_steps=False), _time(end, "end", whole_steps=False)
    mine = _mine(store, actor)
    found = [(rec, b) for rec, b in mine if span(b)[0] < hi and lo < span(b)[1]]
    return sorted(found, key=lambda rb: (rb[1]["start"], rb[0]["id"], rb[1]["id"])), sorted({rec["id"] for rec, _ in mine})


def bookable_records(store, actor):
    """The records this person may book now: lab records of a type with a ``bookable`` setting that they see and that take bookings from
    them (not archived, and the type's ``who`` lets them). In order of type prefix and number, for the list to choose from."""
    out = []
    for rec in store.records.values():
        schema = store.schemas.get(rec["type"])
        if schema is not None and perms.is_bookable(rec, schema) and store.readable(actor, rec["id"]) and perms.can_book(actor, rec, schema):
            out.append(rec)
    return sorted(out, key=lambda r: ((ids.parse(r["id"]).prefix, ids.parse(r["id"]).number)))


def cancellable(actor, booking, now=None):
    """Whether this person may cancel this booking now: the person who made it or an administrator, while it has not ended or been
    cancelled."""
    return perms.can_cancel(actor, booking) and not booking.get("cancelled_at") and span(booking)[1] > (now or lab_now())


def find(store, actor, rid, booking_id):
    """One booking of a record this person sees (NotFound for a record they do not see, or no such booking)."""
    _target(store, actor, rid)
    for _, path in _files(store, rid):
        for b in _read(path):
            if b["id"] == booking_id:
                return b
    raise NotFound(booking_id)


def changeable(actor, rec, schema, booking, now=None):
    """Whether this person may change this booking now: the person who made it or an administrator (a block: administrators), while it
    has not ended or been cancelled, and while the record takes bookings from them."""
    if not cancellable(actor, booking, now):
        return False
    return perms.can_block(actor, rec, schema) if booking.get("block") else perms.can_book(actor, rec, schema)


# ---------------------------------------------------------------------------------------------- writing
def _when(b):
    first, last = span(b)
    return f"{first:%d %b %H:%M} to {last:%H:%M}" if first.date() == last.date() else f"{first:%d %b %H:%M} to {last:%d %b %H:%M}"


def _vet(store, actor, rules, start, end, note, block, now, files, old=None, skip=None):
    """The checks a booking passes whether it is new or changed. Returns (start, end, note) as datetimes and text, or raises
    ValidationError (the times and the note) or Conflict (the time is taken). ``old`` is the (start, end) of a booking that is being
    changed and ``skip`` its ID: its own time is free for it, it does not count in its own run, and one that has begun keeps its start.
    Limits on the length and on how far ahead are not asked again when the times stay as they were."""
    errors, times = {}, {}
    for field, value in (("start", start), ("end", end)):
        try:
            times[field] = _time(value, field)
        except ValidationError as e:
            errors.update(e.errors)
    first, last = times.get("start"), times.get("end")
    note = " ".join(str(note or "").split())
    if len(note) > NOTE_MAX:
        errors["note"] = f"the note can be {NOTE_MAX} characters at most"
    if old and old[0] <= now:                                                       # it has begun: the start stays, the end is not in the past
        if first and first != old[0]:
            errors["start"] = "this booking has begun: its start cannot change"
        if last and last <= current_step(now):
            errors["end"] = "that time has passed"
    elif first and first < current_step(now):
        errors["start"] = "that time has passed"
    if first and last and last <= first:
        errors["end"] = "the end must be after the start"
    same = old is not None and (first, last) == old
    if first and last and last > first and not block and not same:
        if last - first > dt.timedelta(hours=rules["max_hours"]):
            errors["end"] = f"a booking can last {plural(rules['max_hours'], 'hour')} at most"
        elif "end" not in errors:                                                    # bookings that touch one's own are one run
            own = [span(b) for _, _, items in files for b in items
                   if b["by"] == actor["uid"] and b["id"] != skip and not b["block"] and not b["cancelled_at"]]
            run_first, run_last = run_of(own, first, last)
            if run_last - run_first > dt.timedelta(hours=rules["max_hours"]):
                errors["end"] = (f"with your bookings right next to it this would be {length_words(run_last - run_first)} in a row; "
                                 f"the longest is {plural(rules['max_hours'], 'hour')}")
    if first and not block and not same and "start" not in errors and first.date() > now.date() + dt.timedelta(days=rules["days_ahead"]):
        errors["start"] = f"you can book {plural(rules['days_ahead'], 'day')} ahead at most"
    if errors:
        raise ValidationError(errors)
    for month, _, items in files:
        for b in items:
            if month <= fmt(last)[:7] and not b["cancelled_at"] and b["id"] != skip:
                old_first, old_last = span(b)
                if first < old_last and old_first < last:                            # the one rule of overlap
                    what = f"blocked ({b['note']})" if b["block"] and b["note"] else "blocked" if b["block"] else f"booked by {store.person_name(b['by'])}"
                    raise Conflict(f"That time is already {what}: {_when(b)}.")
    return first, last, note


def book(store, actor, rid, start, end, note="", block=False, now=None):
    """Book a record from ``start`` to ``end``, or with ``block`` block the time (administrators). Returns the booking.

    Raises NotFound (a record this person does not see, or that cannot be booked), Forbidden (not allowed to book, or to block),
    ValidationError (the times: the quarter hour, the end after the start, not in the past, the longest booking, how far ahead; the
    note; an archived record), Conflict (the time is taken) and ReadOnly (maintenance). A block has no longest length and no limit
    ahead; every other rule holds for it."""
    now = now or lab_now()
    store._writable(actor)
    with store._write_lock():
        rec, schema = _target(store, actor, rid)
        rules = perms.bookable_setting(schema)
        if rec.get("archived"):
            raise ValidationError({"item": f"{rid} is archived: it takes no new bookings"})
        if block and not perms.can_block(actor, rec, schema):
            raise Forbidden("only administrators can block a time")
        if not block and not perms.can_book(actor, rec, schema):
            raise Forbidden("only administrators can book this")
        files = [(month, path, _read(path)) for month, path in _files(store, rid)]
        first, last, note = _vet(store, actor, rules, start, end, note, block, now, files)
        taken = {b["id"] for _, _, items in files for b in items}
        bid = next(x for x in iter(lambda: secrets.token_hex(4), None) if x not in taken)
        path = os.path.join(_folder(store, rid), fmt(first)[:7] + ".json")
        items = next((items for _, p, items in files if p == path), [])
        booking = dict(id=bid, start=fmt(first), end=fmt(last), by=actor["uid"], note=note, block=bool(block),
                       created_at=now.replace(microsecond=0).isoformat(), cancelled_at=None, cancelled_by=None)
        os.makedirs(_folder(store, rid), exist_ok=True)
        _write(path, items + [booking])
        store.commit([path], f"{rid}: book by {actor['uid']}", actor)
    return booking


def change(store, actor, rid, booking_id, start, end, note="", now=None):
    """Change a booking's times and note: the person who made it or an administrator (a block: administrators), while it has not ended
    or been cancelled. The same checks as for a new booking; one that has begun keeps its start. It stays that person's booking and keeps
    its ID. When nothing differs nothing is written. Returns the booking.

    Raises NotFound (a record this person does not see, or no such booking), Forbidden, ValidationError, Conflict (the time is taken,
    or the booking is cancelled or over) and ReadOnly (maintenance)."""
    now = now or lab_now()
    store._writable(actor)
    with store._write_lock():
        rec, schema = _target(store, actor, rid)
        rules = perms.bookable_setting(schema)
        files = [(month, path, _read(path)) for month, path in _files(store, rid)]
        found = next(((path, items, b) for _, path, items in files for b in items if b["id"] == booking_id), None)
        if found is None:
            raise NotFound(booking_id)
        path, items, old = found
        block = bool(old["block"])
        if rec.get("archived"):
            raise ValidationError({"item": f"{rid} is archived: its bookings do not change"})
        if not perms.can_cancel(actor, old):
            raise Forbidden("only the person who booked, or an administrator, can change this booking")
        if block and not perms.can_block(actor, rec, schema):
            raise Forbidden("only administrators can change a block")
        if not block and not perms.can_book(actor, rec, schema):
            raise Forbidden("only administrators can book this")
        if old["cancelled_at"]:
            raise Conflict("this booking is cancelled")
        old_span = span(old)
        if old_span[1] <= now:
            raise Conflict("this booking has ended: it stays in the record")
        first, last, note = _vet(store, actor, rules, start, end, note, block, now, files, old=old_span, skip=booking_id)
        if (first, last, note) == (*old_span, old["note"]):
            return old
        new = dict(old, start=fmt(first), end=fmt(last), note=note)
        target = os.path.join(_folder(store, rid), fmt(first)[:7] + ".json")
        if target == path:
            _write(path, [new if b["id"] == booking_id else b for b in items])
            paths = [path]
        else:
            _write(path, [b for b in items if b["id"] != booking_id])
            _write(target, next((others for _, p, others in files if p == target), []) + [new])
            paths = [path, target]
        store.commit(paths, f"{rid}: change booking by {actor['uid']}", actor)
    return new


def cancel(store, actor, rid, booking_id, now=None):
    """Cancel a booking: the person who made it or an administrator, while it has not ended. It stays in its file, marked with when and
    by whom. Returns the booking."""
    now = now or lab_now()
    store._writable(actor)
    with store._write_lock():
        _target(store, actor, rid)
        for _, path in _files(store, rid):
            items = _read(path)
            for b in items:
                if b["id"] != booking_id:
                    continue
                if not perms.can_cancel(actor, b):
                    raise Forbidden("only the person who booked, or an administrator, can cancel this booking")
                if b["cancelled_at"]:
                    raise Conflict("this booking is already cancelled")
                if span(b)[1] <= now:
                    raise Conflict("this booking has ended: it stays in the record")
                b["cancelled_at"], b["cancelled_by"] = now.replace(microsecond=0).isoformat(), actor["uid"]
                _write(path, items)
                store.commit([path], f"{rid}: cancel booking by {actor['uid']}", actor)
                return b
    raise NotFound(booking_id)
