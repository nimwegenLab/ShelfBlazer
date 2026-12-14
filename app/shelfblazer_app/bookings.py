"""Booking pages (design section 21): the week of a record that can be booked (``GET /r/<ID>/book``), booking it and cancelling
(``POST /r/<ID>/book`` and ``POST /r/<ID>/book/<booking>/cancel``). ``?day=`` shows one day instead of the week, for a phone.

The week is an HTML table: one row for every 15 minutes, one column for every day, and a booking is a cell with a ``rowspan``. That needs
no script and no positioning. The working hours (07:00 to 20:00) show by default, the whole day on request; a booking is cut at the edges of
a day and of the hours shown, and the cell says where it goes on. The rules are in shelfblazer/bookings.py: this module only shows them.
"""
import datetime as dt

from fastapi.responses import HTMLResponse, RedirectResponse
from starlette.requests import Request

from shelfblazer import bookings, perms
from shelfblazer.errors import Conflict, Forbidden, ReadOnly, ValidationError
from .views import hue_of

WORKDAY, WHOLE_DAY = (7, 20), (0, 24)               # the hours shown by default, and on request
SLOT = dt.timedelta(minutes=bookings.STEP)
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


def build_grid(days, found, hours, step_now, label_of, mine_uid, change_for=None):
    """The rows of the table: [{"hour": "08:00" or None, "cells": [cell, ...]}], with only the cells that start in the row (the others
    are covered by a ``rowspan`` above). A cell is a free quarter (``free``, its ``slot``, whether it is ``past``) or a booking
    (``rowspan`` and what to say). A booking is cut at the day and at the hours; one that a hand-edited file lets overlap another
    is cut at the end of the one before it, so the table always has exactly one cell for every quarter."""
    first_hour, last_hour = hours
    nrows = (last_hour - first_hour) * 60 // bookings.STEP
    covered = object()                                       # in the column, below the cell that spans it
    columns = []
    for day in days:
        top = dt.datetime.combine(day, dt.time()) + dt.timedelta(hours=first_hour)
        bottom = top + nrows * SLOT
        cells, cursor = [None] * nrows, 0
        for b in found:
            start, end = bookings.span(b)
            cut_start, cut_end = max(start, top), min(end, bottom)
            if cut_start >= cut_end:
                continue
            row = max((cut_start - top) // SLOT, cursor)
            stop = -((top - cut_end) // SLOT)                # the row where it ends, rounded up
            if stop <= row:
                continue
            block = bool(b["block"])
            who = (f"Blocked: {b['note']}" if b["note"] else "Blocked") if block else ("You" if b["by"] == mine_uid else label_of(b["by"]))
            cells[row] = dict(rowspan=stop - row, who=who, note="" if block else b["note"], block=block, mine=b["by"] == mine_uid, hue=hue_of(b["by"]),
                              before=label_for(start, day) if start < top else "", after=label_for(end, day) if end > bottom else "",
                              title=f"{who}, {when(b)}" + (f": {b['note']}" if b["note"] and not block else ""), id=b["id"],
                              change=change_for(b) if change_for else "")
            cells[row + 1:stop] = [covered] * (stop - row - 1)
            cursor = stop
        for row in range(nrows):
            if cells[row] is None:
                slot = top + row * SLOT
                cells[row] = dict(free=True, slot=bookings.fmt(slot), past=slot < step_now)
        columns.append(cells)
    return [dict(hour=f"{first_hour + row // 4:02d}:00" if row % 4 == 0 else None, cells=[col[row] for col in columns if col[row] is not covered])
            for row in range(nrows)]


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
        query = ["from=me"] if me else ([f"week={week}"] if week else []) + (["full=1"] if full else []) + ([f"day={day}"] if day else [])
        return f"/r/{rid}/book/{booking_id}" + ("?" + "&".join(query) if query else "")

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
        rows = build_grid(days, found, hours, bookings.current_step(now), c.display, user["uid"], link_of)
        rules = perms.bookable_setting(schema)
        can_book, can_block = perms.can_book(user, rec, schema) and not paused, perms.can_block(user, rec, schema) and not paused
        why_not = ("" if can_book or can_block else "Booking is paused during maintenance." if paused else f"This {schema['name'].lower()} is archived: it takes no new bookings."
                   if rec["archived"] else f"Only administrators can book this {schema['name'].lower()}.")
        start, end = default_times(now)
        items = [dict(b, who="You" if b["by"] == user["uid"] else c.display(b["by"]), when=when(b), cancel=not paused and bookings.cancellable(user, b, now), change=link_of(b))
                 for b in found]
        errors = errors or {}
        return c.render(request, "booking.html", status=status, rec=rec, schema=schema, rows=rows, items=items, full=full,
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
        week, full = monday_text(str(form.get("week", ""))), form.get("full") == "1"
        shown = parse_day(str(form.get("day", "")), None)
        back = "/me/bookings" if form.get("from") == "me" else day_url(key, shown, full) if shown else week_url(key, week, full)       # nothing else is followed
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
        return dict(week=monday_text(str(data.get("week", ""))), full=data.get("full") == "1", day=parse_day(str(data.get("day", "")), None), me=data.get("from") == "me")

    def back_url(rid, back):
        return "/me/bookings" if back["me"] else day_url(rid, back["day"], back["full"]) if back["day"] else week_url(rid, back["week"], back["full"])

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
        typed = dict(start=str(form.get("start", "")).strip(), end=str(form.get("end", "")).strip(), note=str(form.get("note", "")))
        before = bookings.find(store, user, key, booking_id)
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
            return RedirectResponse("/me/bookings", 303)
        return RedirectResponse(day_url(key, made["start"][:10], back["full"]) if back["day"] else week_url(key, monday_text(made["start"][:10]), back["full"]), 303)

    @app.get("/me/bookings", response_class=HTMLResponse)
    async def my_bookings(request: Request):
        """The person's own bookings that have not ended, over every record they may see (a record that is hidden from them is not listed)."""
        user = c.need_user(request)
        now = bookings.lab_now()
        paused = store.read_only() is not None and not perms.is_admin(user)
        items = [dict(rid=rec["id"], name=rec["name"], id=b["id"], note=b["note"], when=when(b), week=monday_of(bookings.span(b)[0].date()).isoformat(), cancel=not paused,
                      change=change_url(rec["id"], b["id"], me=True) if not paused and bookings.changeable(user, rec, store.schemas[rec["type"]], b, now) else "")
                 for rec, b in bookings.my_bookings(store, user, now)]
        return c.render(request, "my_bookings.html", items=items)
