"""Booking pages (design section 21): the week of a record that can be booked, ``GET /r/<ID>/book``.

The week is an HTML table: one row for every 15 minutes, one column for every day, and a booking is a cell with a ``rowspan``. That needs
no script and no positioning. The working hours (07:00 to 20:00) show by default, the whole day on request; a booking is cut at the edges of
a day and of the hours shown, and the cell says where it goes on. The rules are in shelfblazer/bookings.py: this module only shows them.
"""
import datetime as dt

from fastapi.responses import HTMLResponse, RedirectResponse
from starlette.requests import Request

from shelfblazer import bookings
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


def build_grid(days, found, hours, step_now, label_of, mine_uid):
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
                              title=f"{who}, {when(b)}" + (f": {b['note']}" if b["note"] and not block else ""), id=b["id"])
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


def register(app, c):
    store = c.store

    def week_url(rid, week=None, full=False):
        query = [f"week={week}"] if week else []
        return f"/r/{rid}/book" + (("?" + "&".join(query + (["full=1"] if full else []))) if query or full else "")

    def week_page(request, user, rid, week="", full=False, status=200):
        """The week of the record ``rid``: ``week`` is any day of it (today when it is not a date)."""
        now = bookings.lab_now()
        monday = monday_of(parse_day(week, now.date()))
        days = [monday + dt.timedelta(days=i) for i in range(7)]
        hours = WHOLE_DAY if full else WORKDAY
        found = bookings.list_bookings(store, user, rid, dt.datetime.combine(monday, dt.time()), dt.datetime.combine(monday + dt.timedelta(days=7), dt.time()))
        rec = store.records[rid]
        rows = build_grid(days, found, hours, bookings.current_step(now), c.display, user["uid"])
        items = [dict(b, who="You" if b["by"] == user["uid"] else c.display(b["by"]), when=when(b)) for b in found]
        return c.render(request, "booking.html", status=status, rec=rec, schema=store.schemas[rec["type"]], rows=rows, items=items, full=full,
                        days=[dict(label=f"{d:%a} {d.day}", today=d == now.date()) for d in days],
                        week_label=f"week of {monday.day} {monday:%b %Y}", hours=(f"{hours[0]:02d}:00", f"{hours[1]:02d}:00"),
                        prev_url=week_url(rid, monday - dt.timedelta(days=7), full), next_url=week_url(rid, monday + dt.timedelta(days=7), full),
                        today_url=week_url(rid, None, full), toggle_url=week_url(rid, monday if week else None, not full),
                        outside=0 if full else outside_hours(days, found, hours),
                        working=f"{WORKDAY[0]:02d}:00 to {WORKDAY[1]:02d}:00")

    @app.get("/r/{rid}/book", response_class=HTMLResponse)
    async def book_page(request: Request, rid: str, week: str = "", full: str = ""):
        user = c.need_user(request)
        key = store.resolve(rid, user["uid"])                          # a former prefix of the type opens the record under its new ID
        if key != rid:
            return RedirectResponse(f"/r/{key}/book" + (f"?{request.url.query}" if request.url.query else ""), 302)
        return week_page(request, user, rid, week, full == "1")
