"""Booking pages (design section 21): the week of a record that can be booked (``GET /r/<ID>/book``), booking it and cancelling
(``POST /r/<ID>/book`` and ``POST /r/<ID>/book/<booking>/cancel``). ``?day=`` shows one day instead of the week, for a phone.

The week is an HTML table: one row for every 15 minutes, one column for every day, and a booking is a cell with a ``rowspan``. That needs
no script and no positioning. The working hours (07:00 to 20:00) show by default, the whole day on request; a booking is cut at the edges of
a day and of the hours shown, and the cell says where it goes on. The rules are in shelfblazer/bookings.py: this module only shows them.
"""
import datetime as dt
from urllib.parse import parse_qs

from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from starlette.requests import Request

from shelfblazer import bookings, perms
from shelfblazer.errors import Conflict, Forbidden, ReadOnly, ValidationError
from .views import hue_of, person_hue

WORKDAY, WHOLE_DAY = (7, 20), (0, 24)               # the hours shown by default, and on request
SLOT = dt.timedelta(minutes=bookings.STEP)
COVERED = object()                                  # in a column, below the cell that spans it
FIRST_YEAR, LAST_YEAR = 2000, 2100                  # a week address outside these shows this week


def monday_of(day):
    return day - dt.timedelta(days=day.weekday())


def parse_day(text, fallback):
    """A date from ``2026-12-21``; anything else (or a year nobody means) is the fallback."""
    try:
        day = dt.date.fromisoformat((text or "").strip())
    except ValueError:
        return fallback
    return day if FIRST_YEAR <= day.year <= LAST_YEAR else fallback


def clock(t):
    return f"{t:%H:%M}"


def stamp(t):
    """Tue 15 Dec 10:00 (the day without a zero in front)."""
    return f"{t:%a} {t.day} {t:%b} {t:%H:%M}"


def label_for(t, day):
    """A time on the day shown as 10:00, on another day with that day."""
    return clock(t) if t.date() == day else stamp(t)


def when(b):
    """Tue 15 Dec 10:00 to 11:30, or over midnight Tue 15 Dec 22:00 to Wed 16 Dec 02:00."""
    first, last = bookings.span(b)
    return f"{stamp(first)} to {clock(last) if first.date() == last.date() else stamp(last)}"


def _column(top, nrows, items, describe):
    """The cells of one column of the table, from ``top`` down ``nrows`` quarters: a list with, for each row, a booking's cell (the dict
    ``describe`` makes, with its ``rowspan``) in the row it starts in, COVERED in the rows below it, and None where nothing is booked.
    A booking is cut at the top and the bottom; one that a hand-edited file lets overlap an earlier one is cut so that each row has one cell."""
    bottom = top + nrows * SLOT
    cells, cursor = [None] * nrows, 0
    for b in items:
        start, end = bookings.span(b)
        cut_start, cut_end = max(start, top), min(end, bottom)
        if cut_start >= cut_end:
            continue
        row = max((cut_start - top) // SLOT, cursor)
        stop = -((top - cut_end) // SLOT)                # the row where it ends, rounded up
        if stop <= row:
            continue
        cells[row] = dict(rowspan=stop - row, **describe(b, start, end, top, bottom))
        cells[row + 1:stop] = [COVERED] * (stop - row - 1)
        cursor = stop
    return cells


def _rows(columns, first_hour):
    return [dict(hour=f"{first_hour + row // 4:02d}:00" if row % 4 == 0 else None, cells=[col[row] for col in columns if col[row] is not COVERED])
            for row in range(len(columns[0]))]


def build_grid(days, found, hours, step_now, label_of, mine_uid, change_for=None, hue_for=hue_of):
    """The rows of the table: [{"hour": "08:00" or None, "cells": [cell, ...]}], with only the cells that start in the row (the others
    are covered by a ``rowspan`` above). A cell is a free quarter (``free``, its ``slot``, whether it is ``past``) or a booking
    (``rowspan`` and what to say, and what the small window needs to change it). A booking is cut at the day and at the hours."""
    first_hour, last_hour = hours
    nrows = (last_hour - first_hour) * 60 // bookings.STEP
    columns = []
    for day in days:
        top = dt.datetime.combine(day, dt.time()) + dt.timedelta(hours=first_hour)

        def describe(b, start, end, top, bottom, day=day):
            block = bool(b["block"])
            who = (f"Blocked: {b['note']}" if b["note"] else "Blocked") if block else ("You" if b["by"] == mine_uid else label_of(b["by"]))
            link = change_for(b) if change_for else ""
            return dict(who=who, note="" if block else b["note"], block=block, mine=b["by"] == mine_uid, hue=hue_for(b["by"]),
                        before=label_for(start, day) if start < top else "", after=label_for(end, day) if end > bottom else "",
                        title=f"{who}, {when(b)}" + (f": {b['note']}" if b["note"] and not block else ""), id=b["id"], change=link,
                        start=b["start"], end=b["end"], rawnote=b["note"], begun=start <= step_now)
        cells = _column(top, nrows, found, describe)
        for row in range(nrows):
            if cells[row] is None:
                slot = top + row * SLOT
                cells[row] = dict(free=True, slot=bookings.fmt(slot), past=slot < step_now)
        columns.append(cells)
    return _rows(columns, first_hour)


def build_lane_grid(days, found, hours, step_now, hue_for, change_for=None):
    """The table of a person's own bookings over several items, which may overlap in time: ``found`` is [(record, booking)]. A day gets as
    many columns ("lanes") as it needs to show the bookings side by side; returns (rows, lanes), the number of columns of each day. A free cell carries its
    time, so that a click or a drag on it starts a booking."""
    first_hour, last_hour = hours
    nrows = (last_hour - first_hour) * 60 // bookings.STEP
    columns, lanes = [], []
    for day in days:
        top = dt.datetime.combine(day, dt.time()) + dt.timedelta(hours=first_hour)
        bottom = top + nrows * SLOT
        packed, ends = [], []
        for rec, b in found:
            start, end = bookings.span(b)
            cut_start, cut_end = max(start, top), min(end, bottom)
            if cut_start >= cut_end:
                continue
            lane = next((n for n, last in enumerate(ends) if last <= cut_start), None)
            if lane is None:
                packed.append([])
                ends.append(cut_end)
                lane = len(packed) - 1
            ends[lane] = cut_end
            packed[lane].append(dict(b, _rid=rec["id"], _name=rec["name"]))
        packed = packed or [[]]
        lanes.append(len(packed))

        def describe(b, start, end, top, bottom, day=day):
            label = f"{b['_rid']} {b['_name']}".strip()
            return dict(who=label, note=b["note"], block=False, mine=True, hue=hue_for(b["_rid"]), rid=b["_rid"],
                        before=label_for(start, day) if start < top else "", after=label_for(end, day) if end > bottom else "",
                        title=f"{label}, {when(b)}" + (f": {b['note']}" if b["note"] else ""), id=b["id"], change=change_for(b["_rid"], b) if change_for else "",
                        start=b["start"], end=b["end"], rawnote=b["note"], begun=start <= step_now)
        for items in packed:
            cells = _column(top, nrows, items, describe)
            for row in range(nrows):
                if cells[row] is None:
                    slot = top + row * SLOT
                    cells[row] = dict(free=True, slot=bookings.fmt(slot), past=slot < step_now)
            columns.append(cells)
    return _rows(columns, first_hour), lanes


def outside_hours(days, found, hours):
    """How many bookings have time in these days that falls outside the hours shown."""
    n = 0
    for b in found:
        start, end = bookings.span(b)
        week_from, week_to = dt.datetime.combine(days[0], dt.time()), dt.datetime.combine(days[-1], dt.time()) + dt.timedelta(days=1)
        shown = dt.timedelta()
        for day in days:
            top = dt.datetime.combine(day, dt.time()) + dt.timedelta(hours=hours[0])
            shown += max(dt.timedelta(), min(end, dt.datetime.combine(day, dt.time()) + dt.timedelta(hours=hours[1])) - max(start, top))
        if shown < min(end, week_to) - max(start, week_from):
            n += 1
    return n


def default_times(now):
    """The form starts at the next full hour and lasts an hour."""
    start = bookings.current_step(now).replace(minute=0) + dt.timedelta(hours=1)
    return bookings.fmt(start), bookings.fmt(start + dt.timedelta(hours=1))


def register(app, c):
    store = c.store
    bookings.lab_timezone()                                  # a time zone that does not exist stops the start with a sentence

    def week_url(rid, week=None, full=False):
        query = [f"week={week}"] if week else []
        return f"/r/{rid}/book" + (("?" + "&".join(query + (["full=1"] if full else []))) if query or full else "")

    def day_url(rid, day, full=False):
        return f"/r/{rid}/book?day={day}" + ("&full=1" if full else "")

    def change_url(rid, booking_id, week=None, full=False, day=None, me=False):
        """The page that changes a booking, with the view it was opened from, so that saving or leaving comes back to the same place."""
        query = (["from=me"] if me else []) + ([f"week={week}"] if week else []) + (["full=1"] if full else []) + ([f"day={day}"] if day else [])
        return f"/r/{rid}/book/{booking_id}" + ("?" + "&".join(query) if query else "")

    def return_of(week, full=False, day=None, me=False):
        """What the small window sends back with its form: the view it was opened in, so that saving or cancelling returns to it."""
        return "&".join((["from=me"] if me else []) + [f"week={week}"] + (["full=1"] if full else []) + ([f"day={day}"] if day else []))

    def mine_url(week=None, full=False, day=None):
        query = ([f"week={week}"] if week and not day else []) + ([f"day={day}"] if day else []) + (["full=1"] if full else [])
        return "/me/bookings" + ("?" + "&".join(query) if query else "")

    def monday_text(text):
        """The Monday of the week a date is in, as text, or None when it is not a date (an address never repeats what it was given)."""
        day = parse_day(text, None)
        return monday_of(day).isoformat() if day else None

    def week_page(request, user, rid, week="", full=False, status=200, form=None, errors=None, message=None, day=""):
        """The week of the record ``rid``: ``week`` is any day of it (today when it is not a date); with ``day`` (a date) that one day.
        ``form`` and ``errors`` come back after a booking that was refused; ``message`` is a sentence for the top of the page."""
        now = bookings.lab_now()
        one = parse_day(day, None) if day else None
        monday = monday_of(one or parse_day(week, now.date()))
        days = [one] if one else [monday + dt.timedelta(days=i) for i in range(7)]
        hours = WHOLE_DAY if full else WORKDAY
        found = bookings.list_bookings(store, user, rid, dt.datetime.combine(days[0], dt.time()), dt.datetime.combine(days[-1] + dt.timedelta(days=1), dt.time()))
        rec = store.records[rid]
        schema = store.schemas[rec["type"]]
        paused = store.read_only() is not None and not perms.is_admin(user)          # maintenance: only administrators change anything

        def link_of(b):
            return change_url(rid, b["id"], monday.isoformat(), full, one.isoformat() if one else None) \
                if not paused and bookings.changeable(user, rec, schema, b, now) else ""
        colour = lambda uid: person_hue(c.users, uid)
        rows = build_grid(days, found, hours, bookings.current_step(now), c.display, user["uid"], link_of, colour)
        people = sorted({b["by"] for b in found if not b["block"]}, key=lambda uid: (uid != user["uid"], c.display(uid).lower()))        # you first, then by name
        people = [dict(hue=colour(uid), name="You" if uid == user["uid"] else c.display(uid)) for uid in people]
        rules = perms.bookable_setting(schema)
        can_book, can_block = perms.can_book(user, rec, schema) and not paused, perms.can_block(user, rec, schema) and not paused
        why_not = ("" if can_book or can_block else "Booking is paused during maintenance." if paused else f"This {schema['name'].lower()} is archived: it takes no new bookings."
                   if rec["archived"] else f"Only administrators can book this {schema['name'].lower()}.")
        start, end = default_times(now)
        items = [dict(b, who="You" if b["by"] == user["uid"] else c.display(b["by"]), when=when(b), cancel=not paused and bookings.cancellable(user, b, now), change=link_of(b))
                 for b in found]
        pop_return = return_of(monday.isoformat(), full, one.isoformat() if one else None)
        changes = any(it["change"] for it in items)
        create = dict(action=f"/r/{rid}/book", item=rid, full=full, day=one.isoformat() if one else "") if can_book else None          # the small window can book this item
        errors = errors or {}
        return c.render(request, "booking.html", status=status, rec=rec, pop_return=pop_return, changes=changes, create=create, my_hue=colour(user["uid"]), people=people, first_hour=hours[0], last_hour=hours[1], schema=schema, rows=rows, items=items, full=full,
                        days=[dict(label=f"{d:%a} {d.day}", today=d == now.date(), url=None if one else day_url(rid, d, full)) for d in days],
                        monday=monday.isoformat(), single=bool(one), day=one.isoformat() if one else "",
                        week_label=f"{one:%a} {one.day} {one:%b %Y}" if one else f"week of {monday.day} {monday:%b %Y}", hours=(f"{hours[0]:02d}:00", f"{hours[1]:02d}:00"),
                        prev_url=day_url(rid, one - dt.timedelta(days=1), full) if one else week_url(rid, monday - dt.timedelta(days=7), full),
                        next_url=day_url(rid, one + dt.timedelta(days=1), full) if one else week_url(rid, monday + dt.timedelta(days=7), full),
                        today_url=day_url(rid, now.date(), full) if one else week_url(rid, None, full),
                        toggle_url=day_url(rid, one, not full) if one else week_url(rid, monday if week else None, not full),
                        week_view_url=week_url(rid, one.isoformat(), full) if one else "",
                        one_day_url=day_url(rid, now.date() if now.date() in days else monday, full),
                        outside=0 if full else outside_hours(days, found, hours), working=f"{WORKDAY[0]:02d}:00 to {WORKDAY[1]:02d}:00",
                        can_book=can_book, can_block=can_block, why_not=why_not, form=form or dict(start=start, end=end, note="", block=False),
                        errors={k: v for k, v in errors.items() if k in ("start", "end", "note")},
                        banner=message or "; ".join(v for k, v in errors.items() if k not in ("start", "end", "note")),
                        rules=f"A booking lasts {bookings.plural(rules['max_hours'], 'hour')} at most (bookings of yours that touch count as one) and can start up to {bookings.plural(rules['days_ahead'], 'day')} ahead."
                              f" Times are in steps of {bookings.STEP} minutes.")

    @app.get("/r/{rid}/book", response_class=HTMLResponse)
    async def book_page(request: Request, rid: str, week: str = "", full: str = "", day: str = ""):
        user = c.need_user(request)
        key = store.resolve(rid, user["uid"])                          # a former prefix of the type opens the record under its new ID
        if key != rid:
            return RedirectResponse(f"/r/{key}/book" + (f"?{request.url.query}" if request.url.query else ""), 302)
        return week_page(request, user, rid, week, full == "1", day=day)

    async def read_form(request):
        form = await request.form()
        c.check_csrf(request, form)
        return form

    @app.post("/r/{rid}/book")
    async def book_submit(request: Request, rid: str):
        user = c.need_user(request)
        key = store.resolve(rid, user["uid"])
        form = await read_form(request)
        full = form.get("full") == "1"
        typed = dict(start=str(form.get("start", "")).strip(), end=str(form.get("end", "")).strip(), note=str(form.get("note", "")), block=form.get("block") == "on")
        week = typed["start"][:10]
        shown = parse_day(str(form.get("day", "")), None)                    # the form came from the one-day view: stay in it
        again = (parse_day(week, shown) or shown).isoformat() if shown else ""
        try:
            made = bookings.book(store, user, key, typed["start"], typed["end"], note=typed["note"], block=typed["block"])
        except ValidationError as e:
            return week_page(request, user, key, week, full, 422, typed, e.errors, day=again)
        except Conflict as e:
            return week_page(request, user, key, week, full, 409, typed, {"conflict": str(e)}, day=again)
        except ReadOnly as e:
            return week_page(request, user, key, week, full, 503, typed, message=str(e), day=again)
        c.flash(request, f"Booked {key}: {when(made)}." if not made["block"] else f"Blocked {key}: {when(made)}.")
        return RedirectResponse(day_url(key, made["start"][:10], full) if shown else week_url(key, monday_text(made["start"][:10]), full), 303)

    @app.post("/r/{rid}/book/{booking_id}/cancel")
    async def cancel_submit(request: Request, rid: str, booking_id: str):
        user = c.need_user(request)
        key = store.resolve(rid, user["uid"])
        form = await read_form(request)
        view = back_of(form)
        week, full, shown = view["week"], view["full"], view["day"]
        back = back_url(key, view)                                 # nothing else is followed
        try:
            done = bookings.cancel(store, user, key, booking_id)
        except Conflict as e:                                      # already cancelled, or over: say so on the week
            c.flash(request, f"Not cancelled: {e}.".replace("..", "."), "err")
        except ReadOnly as e:
            return week_page(request, user, key, week or "", full, 503, message=str(e), day=shown.isoformat() if shown else "")
        else:
            c.flash(request, f"Cancelled: {when(done)}.")
        return RedirectResponse(back, 303)

    def back_of(data):
        """Where a change page came from (the week, the whole-day switch, the one-day view, or My bookings): from the address or the form."""
        if data.get("return"):                                   # the small window sends the whole view as one value, "from=me&week=2026-12-14&full=1"
            data = {k: v[0] for k, v in parse_qs(str(data["return"])[:200], max_num_fields=6).items()}
        return dict(week=monday_text(str(data.get("week", ""))), full=data.get("full") == "1", day=parse_day(str(data.get("day", "")), None), me=data.get("from") == "me")

    def back_url(rid, back):
        if back["me"]:
            return mine_url(back["week"], back["full"], back["day"].isoformat() if back["day"] else None)
        return day_url(rid, back["day"], back["full"]) if back["day"] else week_url(rid, back["week"], back["full"])

    def change_page(request, user, rid, booking, back, status=200, form=None, errors=None, message=None):
        rec = store.records[rid]
        rules = perms.bookable_setting(store.schemas[rec["type"]])
        errors = errors or {}
        return c.render(request, "booking_change.html", status=status, rec=rec, schema=store.schemas[rec["type"]], booking=booking, when=when(booking),
                        who="You" if booking["by"] == user["uid"] else c.display(booking["by"]), block=bool(booking["block"]),
                        begun=bookings.span(booking)[0] <= bookings.lab_now(), back=back, back_url=back_url(rid, back),
                        form=form or dict(start=booking["start"], end=booking["end"], note=booking["note"]),
                        errors={k: v for k, v in errors.items() if k in ("start", "end", "note")},
                        banner=message or "; ".join(v for k, v in errors.items() if k not in ("start", "end", "note")),
                        rules=f"A booking lasts {bookings.plural(rules['max_hours'], 'hour')} at most (bookings of yours that touch count as one) and can start up to "
                              f"{bookings.plural(rules['days_ahead'], 'day')} ahead. Times are in steps of {bookings.STEP} minutes.")

    def over(b, now):
        """Why a booking can no longer be changed, or an empty text."""
        return "it is cancelled" if b["cancelled_at"] else "it has ended" if bookings.span(b)[1] <= now else ""

    @app.get("/r/{rid}/book/{booking_id}", response_class=HTMLResponse)
    async def change_form(request: Request, rid: str, booking_id: str):
        user = c.need_user(request)
        key = store.resolve(rid, user["uid"])
        found = bookings.find(store, user, key, booking_id)                      # not found for a record the person does not see
        back = back_of(request.query_params)
        if not perms.can_cancel(user, found):
            raise Forbidden("only the person who booked, or an administrator, can change this booking")
        reason = over(found, bookings.lab_now())
        if reason:
            c.flash(request, f"Not changed: {reason}.", "err")
            return RedirectResponse(back_url(key, back), 303)
        rec = store.records[key]
        if not bookings.changeable(user, rec, store.schemas[rec["type"]], found, bookings.lab_now()):
            raise Forbidden("this booking cannot be changed now")
        return change_page(request, user, key, found, back)

    @app.post("/r/{rid}/book/{booking_id}")
    async def change_submit(request: Request, rid: str, booking_id: str):
        user = c.need_user(request)
        key = store.resolve(rid, user["uid"])
        form = await read_form(request)
        back = back_of(form)
        before = bookings.find(store, user, key, booking_id)
        typed = dict(start=str(form.get("start", "")).strip(), end=str(form.get("end", "")).strip(),
                     note=str(form["note"]) if "note" in form else before["note"])             # the small window has no note: it stays as it was
        if perms.can_cancel(user, before) and (reason := over(before, bookings.lab_now())):
            c.flash(request, f"Not changed: {reason}.", "err")
            return RedirectResponse(back_url(key, back), 303)
        try:
            made = bookings.change(store, user, key, booking_id, typed["start"], typed["end"], note=typed["note"])
        except ValidationError as e:
            return change_page(request, user, key, before, back, 422, typed, e.errors)
        except Conflict as e:
            return change_page(request, user, key, before, back, 409, typed, {"conflict": str(e)})
        except ReadOnly as e:
            return change_page(request, user, key, before, back, 503, typed, message=str(e))
        c.flash(request, "Nothing was changed." if made == before else f"Changed {key}: {when(made)}.")
        if back["me"]:
            return RedirectResponse(mine_url(monday_text(made["start"][:10]) if back["week"] else None, back["full"], made["start"][:10] if back["day"] else None), 303)
        return RedirectResponse(day_url(key, made["start"][:10], back["full"]) if back["day"] else week_url(key, monday_text(made["start"][:10]), back["full"]), 303)

    @app.post("/me/bookings")
    async def book_from_mine(request: Request):
        """Book an item chosen on My bookings. What is refused is said on the page it comes back to (this is the small window's form)."""
        user = c.need_user(request)
        form = await read_form(request)
        back = back_of(form)
        item = str(form.get("item", "")).strip()
        start, end = str(form.get("start", "")).strip(), str(form.get("end", "")).strip()
        key = store.resolve(item, user["uid"])
        try:
            made = bookings.book(store, user, key, start, end, note=str(form.get("note", "")))
        except ValidationError as e:
            labels = {"start": "From", "end": "To", "note": "Note"}
            c.flash(request, "Not booked: " + "; ".join(f"{labels[k]}: {v}" if k in labels else v for k, v in e.errors.items()) + ".", "err")
            return RedirectResponse(back_url(key, back), 303)
        except (Conflict, ReadOnly) as e:
            c.flash(request, f"Not booked: {e}".replace("..", "."), "err")
            return RedirectResponse(back_url(key, back), 303)
        c.flash(request, f"Booked {key}: {when(made)}.")
        return RedirectResponse(mine_url(monday_text(made["start"][:10]) if back["week"] else None, back["full"], made["start"][:10] if back["day"] else None), 303)

    @app.get("/me/bookings/check")
    async def check_time(request: Request, item: str = "", start: str = "", end: str = ""):
        """What is in the way of a booking of this item from ``start`` to ``end``: ``{"message": ...}``, a sentence for each booking or block
        that has any of the time, or an empty text. The small window asks it before the person presses Book; the booking itself is checked
        again when it is made. A time that is not a time has nothing in the way."""
        user = c.need_user(request)
        key = store.resolve(item.strip(), user["uid"])
        try:
            taken = bookings.list_bookings(store, user, key, start.strip(), end.strip())            # an item the person does not see is not found
        except ValidationError:
            taken = []
        rec = store.records[key]
        label = f"{rec['id']} {rec['name']}".strip()
        said = []
        for b in taken:
            what = (f"blocked ({b['note']})" if b["note"] else "blocked") if b["block"] else f"booked by {'You' if b['by'] == user['uid'] else c.display(b['by'])}"
            said.append(f"{label} is already {what}: {when(b)}.")
        return JSONResponse({"message": " ".join(said)})

    @app.get("/me/bookings", response_class=HTMLResponse)
    async def my_bookings(request: Request, week: str = "", full: str = "", day: str = ""):
        """A week (or one day) of the person's own bookings over every record they may see, each record in its own colour, and the list of
        their bookings that have not ended below it. A record that is hidden from them is neither shown nor counted."""
        user = c.need_user(request)
        now = bookings.lab_now()
        whole = full == "1"
        one = parse_day(day, None) if day else None
        monday = monday_of(one or parse_day(week, now.date()))
        days = [one] if one else [monday + dt.timedelta(days=i) for i in range(7)]
        hours = WHOLE_DAY if whole else WORKDAY
        paused = store.read_only() is not None and not perms.is_admin(user)
        found, ranked = bookings.my_calendar(store, user, dt.datetime.combine(days[0], dt.time()), dt.datetime.combine(days[-1] + dt.timedelta(days=1), dt.time()))
        hues = {rid: 1 + n % 8 for n, rid in enumerate(ranked)}                         # a record keeps its colour from week to week

        def link_of(rid, b):
            rec = store.records[rid]
            return change_url(rid, b["id"], monday.isoformat(), whole, one.isoformat() if one else None, me=True) \
                if not paused and bookings.changeable(user, rec, store.schemas[rec["type"]], b, now) else ""
        rows, lanes = build_lane_grid(days, found, hours, bookings.current_step(now), hues.get, link_of)
        shown = []
        for rec, _ in found:
            if rec["id"] not in [r["rid"] for r in shown]:
                shown.append(dict(rid=rec["id"], name=rec["name"], hue=hues[rec["id"]], url=week_url(rec["id"], monday.isoformat()) if not one else day_url(rec["id"], one)))
        coming = [dict(rid=rec["id"], name=rec["name"], id=b["id"], note=b["note"], when=when(b), week=monday_of(bookings.span(b)[0].date()).isoformat(), cancel=not paused,
                       change=change_url(rec["id"], b["id"], me=True) if not paused and bookings.changeable(user, rec, store.schemas[rec["type"]], b, now) else "")
                  for rec, b in bookings.my_bookings(store, user, now)]
        mon, mon_day = monday.isoformat(), one.isoformat() if one else None
        changes = any(link_of(rec["id"], b) for rec, b in found)
        choices = []                                                                      # [(type name, [(ID, "ID name")])]: what a click on the free calendar can book
        if not paused:
            for slug in store.ordered_slugs():
                group = [(rec["id"], f"{rec['id']} {rec['name']}".strip()) for rec in bookings.bookable_records(store, user) if rec["type"] == slug]
                if group:
                    choices.append((store.schemas[slug]["name"] + "s", group))
        pop_return = return_of(mon, whole, mon_day, me=True)
        return c.render(request, "my_bookings.html", items=coming, changes=changes, choices=choices, my_hue=person_hue(c.users, user["uid"]), first_hour=hours[0], last_hour=hours[1], rows=rows, legend=shown, found=bool(found), full=whole, single=bool(one), pop_return=pop_return,
                        days=[dict(label=f"{d:%a} {d.day}", today=d == now.date(), lanes=n, url=None if one else mine_url(day=d.isoformat(), full=whole)) for d, n in zip(days, lanes)],
                        week_label=f"{one:%a} {one.day} {one:%b %Y}" if one else f"week of {monday.day} {monday:%b %Y}",
                        prev_url=mine_url(day=(one - dt.timedelta(days=1)).isoformat(), full=whole) if one else mine_url((monday - dt.timedelta(days=7)).isoformat(), whole),
                        next_url=mine_url(day=(one + dt.timedelta(days=1)).isoformat(), full=whole) if one else mine_url((monday + dt.timedelta(days=7)).isoformat(), whole),
                        today_url=mine_url(day=now.date().isoformat(), full=whole) if one else mine_url(None, whole),
                        toggle_url=mine_url(day=mon_day, full=not whole) if one else mine_url(mon if week else None, not whole),
                        week_view_url=mine_url(one.isoformat(), whole) if one else "",
                        one_day_url=mine_url(day=(now.date() if now.date() in days else monday).isoformat(), full=whole),
                        outside=0 if whole else outside_hours(days, [b for _, b in found], hours), working=f"{WORKDAY[0]:02d}:00 to {WORKDAY[1]:02d}:00")
