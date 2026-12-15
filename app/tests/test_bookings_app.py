"""Booking pages (design section 21): the week of a record that can be booked, booking and cancelling, the person's own bookings.

The rules are tested in packages/tests/test_bookings.py; here the pages show them right, and refuse what the rules refuse. The clock is
fixed: it is Monday 14 December 2026, 09:07, in the lab."""
import datetime as dt, json, re
from html.parser import HTMLParser
from unittest import mock

from shelfblazer import bookings
from shelfblazer_app.views import person_hue
from test_app import Base, STRAIN, tags

NOW = dt.datetime(2026, 12, 14, 9, 7)
KIT = {"name": "Kit", "prefix": "KT", "icon": "box", "list_columns": ["id", "name"], "bookable": {"max_hours": 24, "days_ahead": 30, "who": "all"},
       "fields": [{"key": "name", "label": "Name", "type": "text", "required": True}]}
DAYS = 7


class _Calendar(HTMLParser):
    """The table with class "cal": its header cells, and its body rows as lists of cells (tag, attributes, text)."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.heads, self.rows, self.table, self.part, self.cell = [], [], False, None, None

    def handle_starttag(self, tag, attrs):
        a = {k: v or "" for k, v in attrs}
        if tag == "table" and "cal" in a.get("class", "").split():
            self.table = True
        elif self.table and tag in ("thead", "tbody"):
            self.part = tag
        elif self.table and tag == "tr" and self.part == "tbody":
            self.rows.append([])
        elif self.table and tag in ("th", "td"):
            self.cell = dict(a, _tag=tag, _text="")
            (self.heads if self.part == "thead" else self.rows[-1]).append(self.cell)

    def handle_endtag(self, tag):
        if tag == "table":
            self.table = False
        elif tag in ("th", "td"):
            self.cell = None

    def handle_data(self, data):
        if self.cell is not None:
            self.cell["_text"] += data


def calendar(page):
    """(header cells, rows, columns): ``columns`` is one list of the day columns' cells, as a browser lays them out with their rowspans.
    A table a browser would draw with a gap, an overlap or a column of the wrong height fails here."""
    p = _Calendar()
    p.feed(page)
    days = [h for h in p.heads if h["_tag"] == "th"][1:]
    widths = [int(h.get("colspan", "1")) for h in days]                         # a day with bookings side by side has a column for each
    day_of = [d for d, w in enumerate(widths) for _ in range(w)]
    taken = [[None] * sum(widths) for _ in p.rows]
    placed = []
    for r, row in enumerate(p.rows):
        c = 0
        for cell in row:
            if cell["_tag"] == "th":                                            # the hour at the left: one every four rows
                assert cell.get("rowspan") == "4" and r % 4 == 0, (r, cell)
                continue
            while c < len(day_of) and taken[r][c] is not None:
                c += 1
            assert c < len(day_of), f"row {r} has more cells than columns"
            span = int(cell.get("rowspan", "1"))
            for k in range(span):
                assert r + k < len(p.rows), f"a cell in row {r} reaches below the table"
                assert taken[r + k][c] is None, f"two cells share row {r + k}, column {c}"
                taken[r + k][c] = cell
            placed.append(dict(cell, col=c, row=r, span=span, day=day_of[c]))
            c += 1
    for r in range(len(taken)):
        assert None not in taken[r], f"row {r} has a gap"
    return days, p.rows, placed


class Week(Base):
    def setUp(self):
        super().setUp()
        self.root = self.users.get("root")
        self.store.save_schema("kit", KIT, self.root, create=True)
        self.kit = self.create("root", "kit", name="Kit one")
        clock = mock.patch.object(bookings, "lab_now", return_value=NOW)
        clock.start()
        self.addCleanup(clock.stop)
        self.alice, self.bob, self.admin = self.client("alice"), self.client("bob"), self.client("root")

    def book(self, who, start, end, note="", block=False, rid=None):
        return bookings.book(self.store, self.users.get(who), rid or self.kit, start, end, note=note, block=block, now=NOW)

    def page(self, c=None, query="", status=200, rid=None):
        r = (c or self.alice).get(f"/r/{rid or self.kit}/book{query}")
        self.assertEqual(r.status_code, status, r.text[:300])
        return r.text

    def cells(self, page, **want):
        """The booked cells of the table (not the free ones) that have these properties, day by day and from the top of each day."""
        found = [c for c in calendar(page)[2] if "bk" in c.get("class", "").split() and all(c.get(k) == v for k, v in want.items())]
        return sorted(found, key=lambda c: (c["col"], c["row"]))

    def commits(self):
        return int(self.store.git("rev-list", "--count", "HEAD"))

    def at(self, cell, full=False):
        """The time a placed cell starts, as hours and minutes, from its row."""
        first = 0 if full else 7 * 60
        return divmod(first + cell["row"] * 15, 60)


class Page(Week):
    def test_it_needs_a_sign_in(self):
        r = self.client().get(f"/r/{self.kit}/book")
        self.assertEqual(r.status_code, 303)
        self.assertIn("/login", r.headers["location"])

    def test_the_head_names_the_record_and_has_the_tabs(self):
        page = self.page()
        self.assertIn("Kit one", page)
        self.assertEqual([t["_text"] for t in tags(page, "span", class_="idtag")][:1], [self.kit])
        tabs = tags(page, "a", href=f"/r/{self.kit}")
        self.assertTrue(tabs and tabs[0]["_text"] == "Details")
        self.assertEqual([t["_text"] for t in tags(page, "a", href=f"/r/{self.kit}/book", aria_current="page")], ["Book"])
        self.assertIn("week of 14 Dec 2026", page)

    def test_a_week_has_seven_days_from_monday_and_today_is_marked(self):
        days, rows, _ = calendar(self.page())
        self.assertEqual([d["_text"].strip() for d in days], ["Mon 14", "Tue 15", "Wed 16", "Thu 17", "Fri 18", "Sat 19", "Sun 20"])
        self.assertEqual([("today" in d.get("class", "").split()) for d in days], [True] + [False] * 6)
        self.assertEqual(len(rows), 52)                                              # 07:00 to 20:00 in quarters of an hour
        self.assertEqual([r[0]["_text"].strip() for r in rows if r[0]["_tag"] == "th"], [f"{h:02d}:00" for h in range(7, 20)])

    def test_the_whole_day_on_request_and_a_link_to_it(self):
        page = self.page()
        self.assertTrue(tags(page, "a", href=f"/r/{self.kit}/book?full=1"))
        whole = self.page(query="?full=1")
        self.assertEqual(len(calendar(whole)[1]), 96)
        self.assertEqual([r[0]["_text"].strip() for r in calendar(whole)[1] if r[0]["_tag"] == "th"][:2], ["00:00", "01:00"])
        self.assertTrue(tags(whole, "a", href=f"/r/{self.kit}/book"))                 # and back to the working hours

    def test_a_booking_is_a_cell_with_a_row_for_every_quarter(self):
        self.book("bob", "2026-12-15T10:00", "2026-12-15T11:30", note="calibration")
        [cell] = self.cells(self.page())
        self.assertEqual((cell["col"], self.at(cell), cell["span"]), (1, (10, 0), 6))     # Tuesday, 10:00, six quarters
        self.assertIn("Bob B", cell["_text"])
        self.assertIn("calibration", cell["_text"])

    def test_the_free_cells_say_which_quarter_they_are(self):
        free = [c for c in calendar(self.page())[2] if "free" in c.get("class", "").split()]
        self.assertEqual(len(free), 52 * 7)
        self.assertEqual(free[0]["data-slot"], "2026-12-14T07:00")
        self.assertEqual({c["data-slot"] for c in free if c["col"] == 2 and c["row"] in (0, 51)}, {"2026-12-16T07:00", "2026-12-16T19:45"})

    def test_everyone_who_sees_the_record_sees_who_booked_and_my_own_say_you(self):
        self.book("alice", "2026-12-15T10:00", "2026-12-15T11:00")
        self.book("bob", "2026-12-16T10:00", "2026-12-16T11:00")
        for c, mine, other in ((self.alice, "Tue", "Bob B"), (self.bob, "Wed", "Alice A")):
            cells = self.cells(self.page(c))
            self.assertEqual(len(cells), 2)
            self.assertTrue(any("You" in x["_text"] and "mine" in x["class"].split() for x in cells), c)
            self.assertTrue(any(other in x["_text"] for x in cells), c)
        self.assertNotIn("Alice A", " ".join(x["_text"] for x in self.cells(self.page(self.alice))))

    def test_a_block_says_blocked_and_why(self):
        self.book("root", "2026-12-17T13:00", "2026-12-17T17:00", note="maintenance", block=True)
        self.book("root", "2026-12-18T13:00", "2026-12-18T14:00", block=True)
        cells = self.cells(self.page())
        self.assertTrue(all("block" in c["class"].split() for c in cells))
        self.assertEqual(cells[0]["_text"].strip(), "Blocked: maintenance")
        self.assertEqual(cells[1]["_text"].strip(), "Blocked")

    def test_a_cancelled_booking_is_gone_from_the_week(self):
        b = self.book("bob", "2026-12-15T10:00", "2026-12-15T11:00")
        bookings.cancel(self.store, self.users.get("bob"), self.kit, b["id"], now=NOW)
        self.assertEqual(self.cells(self.page()), [])

    def test_a_booking_over_midnight_is_cut_at_the_edges_of_each_day_and_says_it_goes_on(self):
        self.book("bob", "2026-12-15T22:00", "2026-12-16T02:00")
        tue, wed = self.cells(self.page(query="?full=1"), col=1), self.cells(self.page(query="?full=1"), col=2)
        self.assertEqual((self.at(tue[0], True), tue[0]["span"]), ((22, 0), 8))
        self.assertIn("until Wed 16 Dec 02:00", tue[0]["_text"])
        self.assertEqual((self.at(wed[0], True), wed[0]["span"]), ((0, 0), 8))
        self.assertIn("from Tue 15 Dec 22:00", wed[0]["_text"])

    def test_the_working_hours_cut_a_booking_too(self):
        self.book("bob", "2026-12-15T18:00", "2026-12-15T22:00")
        [cell] = self.cells(self.page())
        self.assertEqual((self.at(cell), cell["span"]), ((18, 0), 8))                    # to 20:00
        self.assertIn("until 22:00", cell["_text"])

    def test_a_run_of_several_days_fills_the_days_between(self):
        self.store.save_schema("kit", dict(KIT, bookable=dict(KIT["bookable"], max_hours=72)), self.root)
        self.book("bob", "2026-12-15T08:00", "2026-12-17T08:00")
        cells = self.cells(self.page())
        self.assertEqual([(c["col"], self.at(c), c["span"]) for c in cells], [(1, (8, 0), 48), (2, (7, 0), 52), (3, (7, 0), 4)])

    def test_a_booking_from_the_month_before_shows_in_the_week_that_reaches_into_it(self):
        self.book("bob", "2026-12-31T22:00", "2027-01-01T02:00")
        page = self.page(query="?week=2026-12-28&full=1")
        self.assertEqual([(c["col"], c["span"]) for c in self.cells(page)], [(3, 8), (4, 8)])
        self.assertIn("week of 28 Dec 2026", page)

    def test_bookings_outside_the_working_hours_are_announced_with_a_link(self):
        self.book("bob", "2026-12-15T05:00", "2026-12-15T06:00")
        self.book("bob", "2026-12-16T10:00", "2026-12-16T11:00")
        page = self.page()
        self.assertEqual(self.cells(page, col=1), [])
        self.assertIn("1 booking outside 07:00 to 20:00", page)
        self.assertNotIn("outside 07:00 to 20:00", self.page(query="?full=1"))
        self.book("bob", "2026-12-17T20:00", "2026-12-17T21:00")
        self.assertIn("2 bookings outside 07:00 to 20:00", self.page())

    def test_the_list_under_the_table_has_every_booking_of_the_week(self):
        self.book("bob", "2026-12-15T05:00", "2026-12-15T06:00", note="early")
        self.book("alice", "2026-12-21T10:00", "2026-12-21T11:00")
        page = self.page()
        self.assertIn("Bookings this week", page)
        rows = [r["_text"] for r in tags(page, "tr", class_="item")]
        self.assertEqual(len(rows), 1)
        self.assertIn("Bob B", rows[0])
        self.assertIn("early", rows[0])
        self.assertIn("Tue 15 Dec 05:00 to 06:00", rows[0])
        self.assertIn("No bookings this week", self.page(query="?week=2026-12-28"))


class Weeks(Week):
    def test_the_links_go_to_the_week_before_this_week_and_the_week_after(self):
        page = self.page()
        self.assertEqual([t["_text"].strip() for t in tags(page, "a", class_="prev")], ["‹"])
        self.assertTrue(tags(page, "a", class_="prev", href=f"/r/{self.kit}/book?week=2026-12-07"))
        self.assertTrue(tags(page, "a", class_="next", href=f"/r/{self.kit}/book?week=2026-12-21"))
        self.assertTrue(tags(page, "a", class_="today", href=f"/r/{self.kit}/book"))
        later = self.page(query="?week=2026-12-21&full=1")
        self.assertTrue(tags(later, "a", class_="prev", href=f"/r/{self.kit}/book?week=2026-12-14&full=1"))     # the whole-day view stays
        self.assertTrue(tags(later, "a", class_="today", href=f"/r/{self.kit}/book?full=1"))

    def test_any_day_of_the_week_shows_that_week(self):
        for day in ("2026-12-21", "2026-12-23", "2026-12-27"):
            page = self.page(query=f"?week={day}")
            self.assertIn("week of 21 Dec 2026", page, day)
            self.assertEqual(calendar(page)[0][0]["_text"].strip(), "Mon 21")
        self.assertEqual([("today" in d.get("class", "").split()) for d in calendar(self.page(query="?week=2026-12-21"))[0]], [False] * 7)

    def test_what_is_not_a_date_shows_this_week(self):
        for bad in ("?week=tomorrow", "?week=", "?week=2026-13-40", "?week=0001-01-01", "?week=9999-12-31", "?week=20261221x"):
            self.assertIn("week of 14 Dec 2026", self.page(query=bad), bad)

    def test_the_past_is_shaded_and_the_future_is_not(self):
        free = [c for c in calendar(self.page())[2] if "free" in c.get("class", "").split()]
        past = {c["data-slot"] for c in free if "past" in c["class"].split()}
        self.assertIn("2026-12-14T08:45", past)
        self.assertNotIn("2026-12-14T09:00", past)                                       # the step that has begun still counts
        self.assertFalse({s for s in past if s > "2026-12-14T09:00"})
        last = [c for c in calendar(self.page(query="?week=2026-12-07"))[2] if "free" in c.get("class", "").split()]
        self.assertTrue(all("past" in c["class"].split() for c in last))


class Refused(Week):
    def test_a_record_nobody_may_see_is_not_found_and_shows_nothing(self):
        self.book("alice", "2026-12-15T10:00", "2026-12-15T11:00", note="SECRETNOTE")
        self.store.set_archived(self.kit, self.users.get("root"), True)
        for c in (self.alice, self.bob):
            page = self.page(c, status=404)
            self.assertNotIn("SECRETNOTE", page)
        self.assertIn("SECRETNOTE", self.page(self.admin))

    def test_the_creator_of_an_archived_record_still_sees_its_bookings(self):
        mine = self.create("alice", "kit", name="Alice's kit")
        self.book("alice", "2026-12-15T10:00", "2026-12-15T11:00", rid=mine)
        self.store.set_archived(mine, self.users.get("alice"), True)
        self.assertEqual(len(self.cells(self.page(rid=mine))), 1)
        self.page(self.bob, rid=mine, status=404)

    def test_what_cannot_be_booked_is_not_found(self):
        strain = self.create("alice", "strain", name="s")
        self.page(rid=strain, status=404)
        self.page(rid="KT-99", status=404)
        self.page(rid="nonsense", status=404)
        self.store.save_schema("kit", dict(KIT, permissions={"personal": "all"}), self.root)
        mine = self.store.create("kit", self.users.get("alice"), "Mine", {}, personal=True)
        self.page(rid=mine, status=404)

    def test_any_type_with_the_setting_has_a_page_nothing_is_tied_to_a_name(self):
        self.store.save_schema("strain", dict(STRAIN, bookable={}), self.root)
        strain = self.create("alice", "strain", name="s")
        self.assertEqual(len(calendar(self.page(rid=strain))[1]), 52)                    # any type: only the setting counts

    def test_reading_the_page_changes_nothing(self):
        before = self.commits()
        for query in ("", "?week=2026-12-21", "?full=1"):
            self.page(query=query)
        self.assertEqual(self.commits(), before)

    def test_the_page_has_no_style_attribute_and_no_script_in_it(self):
        """The security policy makes the browser ignore both, silently."""
        self.book("bob", "2026-12-15T10:00", "2026-12-15T11:00")
        page = self.page()
        self.assertNotRegex(page, r"\sstyle=")
        self.assertEqual(re.findall(r"<script(?![^>]*\ssrc=)[^>]*>", page), [])


class Form(Week):
    def submit(self, c, start, end, note="", rid=None, **extra):
        return self.post(c, f"/r/{rid or self.kit}/book", {"start": start, "end": end, "note": note, **extra})

    def listed(self, week_from="2026-12-01T00:00", to="2027-02-01T00:00", rid=None):
        return bookings.list_bookings(self.store, self.root, rid or self.kit, week_from, to)

    def errors(self, page):
        return " ".join(t["_text"] for t in tags(page, "span", class_="err"))

    def uid(self, name):
        return self.users.get(name)["uid"]


class Booking(Form):
    def test_the_form_has_two_date_times_a_note_and_a_button_and_starts_at_the_next_hour(self):
        page = self.page()
        [start] = tags(form_html(page, "bookform"), "input", name="start")
        [end] = tags(form_html(page, "bookform"), "input", name="end")
        self.assertEqual((start["type"], start["step"], start["value"]), ("datetime-local", "900", "2026-12-14T10:00"))
        self.assertEqual((end["type"], end["step"], end["value"]), ("datetime-local", "900", "2026-12-14T11:00"))
        self.assertEqual(len(tags(form_html(page, "bookform"), "input", name="note")), 1)
        self.assertEqual([b["_text"] for b in tags(form_html(page, "bookform"), "button", class_="primary")], ["Book"])
        self.assertTrue(tags(page, "input", name="csrf_token"))
        self.assertEqual(tags(page, "form", action=f"/r/{self.kit}/book", method="post")[0]["class"].split()[0], "edit")

    def test_a_booking_is_saved_as_one_commit_under_the_persons_id_and_the_week_shows_it(self):
        before = self.commits()
        r = self.submit(self.alice, "2026-12-15T10:00", "2026-12-15T11:30", "calibration")
        self.assertEqual((r.status_code, r.headers["location"]), (303, f"/r/{self.kit}/book?week=2026-12-14"))
        self.assertEqual(self.commits(), before + 1)
        self.assertEqual(self.store.git("log", "-1", "--format=%s").strip(), f"{self.kit}: book by {self.uid('alice')}")
        self.assertEqual(self.store.git("log", "-1", "--format=%an").strip(), self.uid("alice"))
        [b] = self.listed()
        self.assertEqual((b["start"], b["end"], b["by"], b["note"]), ("2026-12-15T10:00", "2026-12-15T11:30", self.uid("alice"), "calibration"))
        page = self.alice.get(r.headers["location"]).text
        self.assertIn("Booked", page)
        self.assertIn("Tue 15 Dec 10:00 to 11:30", page)
        self.assertEqual(len(self.cells(page)), 1)

    def test_the_whole_day_view_stays_after_booking(self):
        r = self.submit(self.alice, "2026-12-15T10:00", "2026-12-15T11:00", full="1")
        self.assertEqual(r.headers["location"], f"/r/{self.kit}/book?week=2026-12-14&full=1")

    def test_a_taken_time_is_refused_with_who_has_it_and_nothing_is_written(self):
        self.submit(self.alice, "2026-12-15T10:00", "2026-12-15T11:00")
        before = self.commits()
        r = self.submit(self.bob, "2026-12-15T10:30", "2026-12-15T11:30", "mine please")
        self.assertEqual(r.status_code, 409)
        self.assertIn("already booked by Alice A", r.text)
        self.assertEqual(self.commits(), before)
        self.assertEqual(len(self.listed()), 1)
        [start] = tags(form_html(r.text, "bookform"), "input", name="start")
        self.assertEqual(start["value"], "2026-12-15T10:30")                                   # what was typed stays
        self.assertEqual(tags(form_html(r.text, "bookform"), "input", name="note")[0]["value"], "mine please")

    def test_two_browsers_cannot_get_the_same_time(self):
        a, b = self.client("alice"), self.client("bob")
        results = [self.submit(c, "2026-12-16T14:00", "2026-12-16T15:00").status_code for c in (a, b)]
        self.assertEqual(sorted(results), [303, 409])
        self.assertEqual(len(self.listed()), 1)

    def test_a_booking_next_to_ones_own_counts_with_it(self):
        self.assertEqual(self.submit(self.alice, "2026-12-15T10:00", "2026-12-16T10:00").status_code, 303)
        before = self.commits()
        r = self.submit(self.alice, "2026-12-16T10:00", "2026-12-16T11:00")
        self.assertEqual(r.status_code, 422)
        self.assertIn("25 hours", self.errors(r.text))
        self.assertEqual(self.commits(), before)

    def test_what_the_rules_refuse_comes_back_with_the_reason_next_to_the_field(self):
        for start, end, field, words in (("2026-12-15T10:00", "2026-12-15T09:00", "end", "after the start"),
                                         ("2026-12-15T10:10", "2026-12-15T11:00", "start", "quarter hour"),
                                         ("2026-12-15T10:00", "2026-12-16T10:15", "end", "24 hours"),
                                         ("2026-12-13T10:00", "2026-12-13T11:00", "start", "passed"),
                                         ("2027-02-15T10:00", "2027-02-15T11:00", "start", "30 days"),
                                         ("", "2026-12-15T11:00", "start", "date and a time")):
            before = self.commits()
            r = self.submit(self.alice, start, end)
            self.assertEqual(r.status_code, 422, (start, end))
            self.assertIn(words, self.errors(r.text), (start, end))
            self.assertEqual(self.commits(), before)
        self.assertEqual(self.listed(), [])

    def test_a_note_is_escaped_and_cannot_be_long(self):
        self.submit(self.alice, "2026-12-15T10:00", "2026-12-15T11:00", "<b>bold</b> & more")
        page = self.page(query="?week=2026-12-15")
        self.assertNotIn("<b>bold</b>", page)
        self.assertIn("&lt;b&gt;bold&lt;/b&gt; &amp; more", page)
        r = self.submit(self.alice, "2026-12-15T12:00", "2026-12-15T13:00", "x" * 201)
        self.assertEqual(r.status_code, 422)
        self.assertIn("200 characters", self.errors(r.text))

    def test_it_needs_a_sign_in_and_the_form_token(self):
        anon = self.client().post(f"/r/{self.kit}/book", data={"start": "2026-12-15T10:00", "end": "2026-12-15T11:00"})
        self.assertEqual(anon.status_code, 303)
        self.assertIn("/login", anon.headers["location"])
        r = self.post(self.alice, f"/r/{self.kit}/book", {"start": "2026-12-15T10:00", "end": "2026-12-15T11:00"}, token=False)
        self.assertEqual(r.status_code, 403)
        self.assertEqual(self.listed(), [])

    def test_a_record_that_cannot_be_booked_or_seen_answers_404_and_writes_nothing(self):
        strain = self.create("alice", "strain", name="s")
        self.assertEqual(self.submit(self.alice, "2026-12-15T10:00", "2026-12-15T11:00", rid=strain).status_code, 404)
        self.assertEqual(self.submit(self.alice, "2026-12-15T10:00", "2026-12-15T11:00", rid="KT-99").status_code, 404)
        self.store.set_archived(self.kit, self.users.get("root"), True)
        self.assertEqual(self.submit(self.bob, "2026-12-15T10:00", "2026-12-15T11:00").status_code, 404)
        self.assertFalse(self.store.git("ls-files", "bookings").strip())

    def test_with_who_admin_people_see_the_week_but_no_form_and_cannot_post(self):
        self.store.save_schema("kit", dict(KIT, bookable=dict(KIT["bookable"], who="admin")), self.users.get("root"))
        page = self.page(self.bob)
        self.assertEqual(tags(page, "form", action=f"/r/{self.kit}/book"), [])
        self.assertIn("Only administrators can book this kit", page)
        self.assertEqual(self.submit(self.bob, "2026-12-15T10:00", "2026-12-15T11:00").status_code, 403)
        self.assertEqual(self.submit(self.admin, "2026-12-15T10:00", "2026-12-15T11:00").status_code, 303)
        self.assertTrue(tags(self.page(self.admin), "form", action=f"/r/{self.kit}/book"))

    def test_an_archived_record_shows_why_there_is_no_form(self):
        mine = self.create("alice", "kit", name="Alice's kit")
        self.store.set_archived(mine, self.users.get("alice"), True)
        page = self.page(rid=mine)
        self.assertEqual(tags(page, "form", action=f"/r/{mine}/book"), [])
        self.assertIn("archived", page)
        r = self.submit(self.alice, "2026-12-15T10:00", "2026-12-15T11:00", rid=mine)
        self.assertEqual(r.status_code, 422)
        self.assertEqual(self.listed(rid=mine), [])

    def test_only_administrators_block_a_time_and_a_forged_box_does_not_help(self):
        self.assertEqual(tags(self.page(self.bob), "input", name="block"), [])
        self.assertEqual(len(tags(self.page(self.admin), "input", name="block")), 1)
        self.assertEqual(self.submit(self.bob, "2026-12-17T13:00", "2026-12-17T17:00", "maintenance", block="on").status_code, 403)
        self.assertEqual(self.listed(), [])
        self.assertEqual(self.submit(self.admin, "2026-12-17T13:00", "2026-12-17T17:00", "maintenance", block="on").status_code, 303)
        [b] = self.listed()
        self.assertTrue(b["block"])
        self.assertEqual(self.submit(self.bob, "2026-12-17T14:00", "2026-12-17T15:00").status_code, 409)
        self.assertIn("blocked", self.submit(self.bob, "2026-12-17T14:00", "2026-12-17T15:00").text)

    def test_during_read_only_maintenance_people_cannot_book_but_administrators_can(self):
        self.store.read_only = lambda: {"message": "upgrade"}
        page = self.page(self.bob)
        self.assertEqual(tags(page, "form", action=f"/r/{self.kit}/book"), [])
        r = self.submit(self.bob, "2026-12-15T10:00", "2026-12-15T11:00")
        self.assertEqual(r.status_code, 503)
        self.assertEqual(self.listed(), [])
        self.assertEqual(self.submit(self.admin, "2026-12-15T10:00", "2026-12-15T11:00").status_code, 303)


class Cancelling(Form):
    def setUp(self):
        super().setUp()
        self.mine = self.book("alice", "2026-12-15T10:00", "2026-12-15T11:00", note="mine")
        self.his = self.book("bob", "2026-12-16T10:00", "2026-12-16T11:00", note="his")

    def buttons(self, page):
        return [t["action"] for t in tags(page, "form", class_="cancel")]

    def cancel(self, c, booking, **extra):
        return self.post(c, f"/r/{self.kit}/book/{booking['id']}/cancel", extra)

    def test_a_person_sees_a_cancel_button_on_their_own_bookings_an_administrator_on_all(self):
        mine, his = f"/r/{self.kit}/book/{self.mine['id']}/cancel", f"/r/{self.kit}/book/{self.his['id']}/cancel"
        self.assertEqual(self.buttons(self.page(self.alice)), [mine])
        self.assertEqual(self.buttons(self.page(self.bob)), [his])
        self.assertEqual(sorted(self.buttons(self.page(self.admin))), sorted([mine, his]))

    def test_cancelling_marks_the_booking_in_its_file_and_frees_the_time(self):
        before = self.commits()
        r = self.cancel(self.alice, self.mine)
        self.assertEqual((r.status_code, r.headers["location"]), (303, f"/r/{self.kit}/book"))
        self.assertEqual(self.commits(), before + 1)
        self.assertEqual(self.store.git("log", "-1", "--format=%s").strip(), f"{self.kit}: cancel booking by {self.users.get('alice')['uid']}")
        stored = bookings.list_bookings(self.store, self.root, self.kit, "2026-12-01T00:00", "2027-02-01T00:00", include_cancelled=True)
        self.assertEqual([(b["note"], bool(b["cancelled_at"])) for b in stored], [("mine", True), ("his", False)])
        page = self.alice.get(r.headers["location"]).text
        self.assertIn("Cancelled", page)
        self.assertEqual(len(self.cells(page)), 1)                                           # only Bob's is left
        self.assertEqual(self.post(self.bob, f"/r/{self.kit}/book", {"start": "2026-12-15T10:00", "end": "2026-12-15T11:00"}).status_code, 303)

    def test_the_week_and_the_view_stay_after_cancelling(self):
        r = self.cancel(self.alice, self.mine, week="2026-12-15", full="1")
        self.assertEqual(r.headers["location"], f"/r/{self.kit}/book?week=2026-12-14&full=1")

    def test_someone_else_cannot_but_an_administrator_can(self):
        self.assertEqual(self.cancel(self.bob, self.mine).status_code, 403)
        self.assertEqual(len(self.cells(self.page())), 2)
        self.assertEqual(self.cancel(self.admin, self.mine).status_code, 303)
        self.assertEqual(len(self.cells(self.page())), 1)

    def test_a_booking_that_has_ended_stays_and_is_not_cancelled(self):
        ended = self.book("alice", "2026-12-14T09:00", "2026-12-14T09:30")                  # it is 09:07: running; make it end first
        with mock.patch.object(bookings, "lab_now", return_value=dt.datetime(2026, 12, 14, 9, 30)):
            self.assertEqual(self.buttons(self.page(self.alice)), [f"/r/{self.kit}/book/{self.mine['id']}/cancel"])
            r = self.cancel(self.alice, ended)
        self.assertEqual(r.status_code, 303)
        self.assertIn("ended", self.alice.get(r.headers["location"]).text)
        self.assertIsNone(next(b for b in self.listed_all() if b["id"] == ended["id"])["cancelled_at"])

    def listed_all(self):
        return bookings.list_bookings(self.store, self.root, self.kit, "2026-12-01T00:00", "2027-02-01T00:00", include_cancelled=True)

    def test_a_booking_cannot_be_cancelled_twice_or_unknown_or_without_a_token(self):
        self.cancel(self.alice, self.mine)
        r = self.cancel(self.alice, self.mine)
        self.assertEqual(r.status_code, 303)
        self.assertIn("already cancelled", self.alice.get(r.headers["location"]).text)
        self.assertEqual(self.post(self.alice, f"/r/{self.kit}/book/deadbeef/cancel").status_code, 404)
        r = self.post(self.bob, f"/r/{self.kit}/book/{self.his['id']}/cancel", token=False)
        self.assertEqual(r.status_code, 403)
        self.assertEqual(self.client().post(f"/r/{self.kit}/book/{self.his['id']}/cancel").status_code, 303)
        self.assertEqual(len([b for b in self.listed_all() if not b["cancelled_at"]]), 1)

    def test_a_record_somebody_may_not_see_has_no_cancel_to_try(self):
        self.store.set_archived(self.kit, self.users.get("root"), True)
        self.assertEqual(self.cancel(self.bob, self.his).status_code, 404)
        self.assertEqual(self.cancel(self.alice, self.mine).status_code, 404)

    def test_during_read_only_maintenance_only_administrators_cancel(self):
        self.store.read_only = lambda: {"message": "upgrade"}
        self.assertEqual(self.buttons(self.page(self.alice)), [])
        self.assertEqual(self.cancel(self.alice, self.mine).status_code, 503)
        self.assertEqual(self.cancel(self.admin, self.mine).status_code, 303)


class Start(Base):
    def test_a_time_zone_that_does_not_exist_stops_the_app_with_a_sentence(self):
        from shelfblazer.errors import StoreError
        from shelfblazer_app.web import create_app
        with mock.patch.dict("os.environ", {"SHELFBLAZER_TZ": "Nowhere/Land"}):
            with self.assertRaises(StoreError) as cm:
                create_app(self.repo, self.inst, mcp=False)
        self.assertIn("SHELFBLAZER_TZ", str(cm.exception))

    def test_the_run_command_says_it_in_one_line(self):
        import argparse
        from shelfblazer_app import cli
        with mock.patch.dict("os.environ", {"SHELFBLAZER_TZ": "Nowhere/Land"}), mock.patch("uvicorn.run") as serve:      # never a real server
            with self.assertRaises(SystemExit) as cm:
                cli.cmd_run(argparse.Namespace(data=self.repo, instance=self.inst, https=False, host="127.0.0.1", port=0, forwarded_allow_ips=None))
        self.assertIn("SHELFBLAZER_TZ", str(cm.exception))
        serve.assert_not_called()


class TypesPage(Week):
    def settings(self, c, **extra):
        data = {"name": "Kit", "bookable_present": "1", **extra}
        return self.post(c, "/admin/types/kit/settings", data)

    def stored(self, slug="kit"):
        with open(f"{self.repo}/config/types/{slug}.yaml", encoding="utf-8") as fh:
            return json.load(fh)

    def test_the_type_page_has_the_booking_settings_filled_in(self):
        page = self.admin.get("/admin/types/kit").text
        [on] = tags(page, "input", name="bookable")
        self.assertIn("checked", on)
        self.assertEqual((tags(page, "input", name="book_max_hours")[0]["value"], tags(page, "input", name="book_days_ahead")[0]["value"]), ("24", "30"))
        self.assertEqual(len(tags(page, "input", name="bookable_present")), 1)
        plain = self.admin.get("/admin/types/strain").text
        self.assertNotIn("checked", tags(plain, "input", name="bookable")[0])
        self.assertEqual(tags(plain, "input", name="book_max_hours")[0]["value"], "24")                     # the defaults, until booking is switched on

    def test_an_administrator_switches_booking_on_and_off_and_the_bookings_stay(self):
        strain = self.create("alice", "strain", name="s")
        r = self.post(self.admin, "/admin/types/strain/settings", {"name": "Strain", "bookable_present": "1", "bookable": "on", "book_max_hours": "6", "book_days_ahead": "14", "book_who": "admin"})
        self.assertEqual(r.status_code, 303)
        self.assertEqual(self.stored("strain")["bookable"], {"max_hours": 6, "days_ahead": 14, "who": "admin"})
        self.assertEqual(self.store.git("log", "-1", "--format=%s").strip(), "type strain: settings")
        self.page(self.admin, rid=strain)                                                                        # the page exists now
        bookings.book(self.store, self.users.get("root"), strain, "2026-12-15T10:00", "2026-12-15T11:00", note="kept", now=NOW)
        r = self.post(self.admin, "/admin/types/strain/settings", {"name": "Strain", "bookable_present": "1"})        # box not ticked
        self.assertNotIn("bookable", self.stored("strain"))
        self.page(rid=strain, status=404)
        self.post(self.admin, "/admin/types/strain/settings", {"name": "Strain", "bookable_present": "1", "bookable": "on", "book_max_hours": "24", "book_days_ahead": "30", "book_who": "all"})
        self.assertIn("kept", self.page(rid=strain, query="?week=2026-12-15"))                                       # the bookings were kept

    def test_values_that_are_not_allowed_are_refused_with_a_sentence(self):
        before = self.stored()
        for hours, days, who in (("0", "30", "all"), ("337", "30", "all"), ("many", "30", "all"), ("", "30", "all"), ("24", "0", "all"), ("24", "366", "all"),
                                 ("24", "x", "all"), ("24", "30", "nobody")):
            r = self.settings(self.admin, bookable="on", book_max_hours=hours, book_days_ahead=days, book_who=who)
            self.assertEqual(r.status_code, 303)
            page = self.admin.get(r.headers["location"]).text
            self.assertTrue(tags(page, "div", class_="err"), (hours, days, who))
            self.assertEqual(self.stored(), before, (hours, days, who))

    def test_a_form_that_does_not_mention_booking_leaves_it_alone(self):
        self.post(self.admin, "/admin/types/kit/settings", {"name": "Kit", "color": "blue"})
        self.assertEqual(self.stored()["bookable"], KIT["bookable"])

    def test_only_administrators_change_it(self):
        r = self.settings(self.alice, bookable="on", book_max_hours="2", book_days_ahead="2", book_who="all")
        self.assertEqual(r.status_code, 403)
        self.assertEqual(self.stored()["bookable"], KIT["bookable"])


class BookLink(Week):
    def test_the_record_page_of_a_bookable_type_has_a_book_link(self):
        page = self.alice.get(f"/r/{self.kit}").text
        self.assertEqual([t["_text"].strip() for t in tags(page, "a", href=f"/r/{self.kit}/book")], ["Book"])
        strain = self.create("alice", "strain", name="s")
        self.assertEqual(tags(self.alice.get(f"/r/{strain}").text, "a", href=f"/r/{strain}/book"), [])

    def test_a_personal_record_has_no_book_link(self):
        self.store.save_schema("kit", dict(KIT, permissions={"personal": "all"}), self.root)
        mine = self.store.create("kit", self.users.get("alice"), "Mine", {}, personal=True)
        page = self.alice.get(f"/r/{mine}").text
        self.assertEqual(tags(page, "a", href=re.compile(r"/book$")), [])

    def test_the_menu_has_my_bookings_where_something_can_be_booked(self):
        page = self.alice.get("/").text
        [link] = tags(page, "a", href="/me/bookings")
        self.assertEqual(link["_text"].strip(), "My bookings")
        self.assertIn("navbook", link["class"].split())
        self.assertEqual([t["_text"].strip() for t in tags(self.alice.get("/me/bookings").text, "a", aria_current="page", class_="navbook")], ["My bookings"])
        shut = {k: v for k, v in KIT.items() if k != "bookable"}
        self.store.save_schema("kit", shut, self.root)
        self.assertEqual(tags(self.alice.get("/").text, "a", href="/me/bookings"), [])

    def test_the_menu_does_not_offer_what_a_person_cannot_see(self):
        self.store.save_schema("kit", dict(KIT, permissions={"read": "admin"}), self.root)
        self.assertEqual(tags(self.alice.get("/").text, "a", href="/me/bookings"), [])
        self.assertEqual(len(tags(self.admin.get("/").text, "a", href="/me/bookings")), 1)


class Mine(Form):
    def test_it_needs_a_sign_in(self):
        r = self.client().get("/me/bookings")
        self.assertEqual(r.status_code, 303)
        self.assertIn("/login", r.headers["location"])

    def test_the_page_lists_my_coming_bookings_in_order_with_the_item_and_a_cancel_button(self):
        other = self.create("root", "kit", name="Kit two")
        later = self.book("alice", "2026-12-18T10:00", "2026-12-18T11:00", note="second", rid=other)
        first = self.book("alice", "2026-12-15T10:00", "2026-12-15T11:30", note="first")
        self.book("bob", "2026-12-16T10:00", "2026-12-16T11:00", note="not mine")
        page = self.alice.get("/me/bookings").text
        rows = tags(page, "tr", class_="item")
        self.assertEqual([("first" in r["_text"], "second" in r["_text"]) for r in rows], [(True, False), (False, True)])
        self.assertIn("Tue 15 Dec 10:00 to 11:30", rows[0]["_text"])
        self.assertIn("Kit one", rows[0]["_text"])
        self.assertNotIn("not mine", page)
        self.assertTrue(tags(page, "a", href=f"/r/{self.kit}/book?week=2026-12-14"))
        self.assertTrue(tags(page, "a", href=f"/r/{other}/book?week=2026-12-14"))
        self.assertEqual(sorted(t["action"] for t in tags(page, "form", class_="cancel")),
                         sorted([f"/r/{self.kit}/book/{first['id']}/cancel", f"/r/{other}/book/{later['id']}/cancel"]))

    def test_what_is_over_or_cancelled_or_a_block_is_not_listed(self):
        self.book("alice", "2026-12-14T09:00", "2026-12-14T09:30", note="running")
        gone = self.book("alice", "2026-12-15T10:00", "2026-12-15T11:00", note="gone")
        bookings.cancel(self.store, self.users.get("alice"), self.kit, gone["id"], now=NOW)
        self.book("root", "2026-12-17T13:00", "2026-12-17T17:00", note="maintenance", block=True)
        page = self.admin.get("/me/bookings").text
        self.assertNotIn("maintenance", page)
        page = self.alice.get("/me/bookings").text
        self.assertIn("running", page)
        self.assertNotIn("gone", page)
        with mock.patch.object(bookings, "lab_now", return_value=dt.datetime(2026, 12, 14, 9, 30)):
            self.assertIn("no bookings coming up", self.alice.get("/me/bookings").text)

    def test_nothing_of_a_record_the_person_can_no_longer_see(self):
        mine = self.create("root", "kit", name="Hidden kit")
        self.book("bob", "2026-12-15T10:00", "2026-12-15T11:00", note="SECRETNOTE", rid=mine)
        self.assertIn("SECRETNOTE", self.bob.get("/me/bookings").text)
        self.store.set_archived(mine, self.users.get("root"), True)
        page = self.bob.get("/me/bookings").text
        self.assertNotIn("SECRETNOTE", page)
        self.assertNotIn("Hidden kit", page)

    def test_cancelling_from_the_page_comes_back_to_it(self):
        b = self.book("alice", "2026-12-15T10:00", "2026-12-15T11:00")
        page = self.alice.get("/me/bookings").text
        self.assertEqual([t["value"] for t in tags(page, "input", name="from")], ["me"])
        r = self.post(self.alice, f"/r/{self.kit}/book/{b['id']}/cancel", {"from": "me"})
        self.assertEqual((r.status_code, r.headers["location"]), (303, "/me/bookings"))
        self.assertIn("Cancelled", self.alice.get("/me/bookings").text)
        r = self.post(self.alice, f"/r/{self.kit}/book/{b['id']}/cancel", {"from": "https://example.org/"})
        self.assertEqual(r.headers["location"], f"/r/{self.kit}/book")                          # nothing but "me" is followed

    def test_reading_the_page_changes_nothing_and_is_clean_html(self):
        self.book("alice", "2026-12-15T10:00", "2026-12-15T11:00", note="<i>x</i>")
        before = self.commits()
        page = self.alice.get("/me/bookings").text
        self.assertEqual(self.commits(), before)
        self.assertNotIn("<i>x</i>", page)
        self.assertNotRegex(page, r"\sstyle=")


class Renamed(Week):
    def test_after_a_new_prefix_the_old_address_leads_to_the_booking_page_with_its_bookings(self):
        self.book("bob", "2026-12-15T10:00", "2026-12-15T11:00", note="kept through the rename")
        self.store.rename_prefix("kit", "KX")
        r = self.alice.get(f"/r/{self.kit}/book?week=2026-12-14&full=1")
        self.assertEqual((r.status_code, r.headers["location"]), (302, "/r/KX-1/book?week=2026-12-14&full=1"))
        self.assertIn("kept through the rename", self.page(rid="KX-1"))
        self.assertEqual(self.post(self.alice, f"/r/{self.kit}/book", {"start": "2026-12-15T12:00", "end": "2026-12-15T13:00"}).status_code, 303)      # a saved form still works
        self.assertEqual(len(self.cells(self.page(rid="KX-1"))), 2)


class HelpText(Week):
    def test_the_help_page_explains_booking_only_where_something_can_be_booked(self):
        page = self.alice.get("/help").text
        self.assertIn('id="booking"', page)
        self.assertTrue(tags(page, "a", href="#booking"))
        self.assertIn("Kits", re.sub(r"<[^>]+>", " ", page[page.index('id="booking"'):]).split("Your account")[0])        # names the types that can be booked
        shut = {k: v for k, v in KIT.items() if k != "bookable"}
        self.store.save_schema("kit", shut, self.root)
        page = self.alice.get("/help").text
        self.assertNotIn('id="booking"', page)
        self.assertEqual(tags(page, "a", href="#booking"), [])

    def test_the_booking_page_links_to_its_help(self):
        self.assertTrue(tags(self.page(), "a", href="/help#booking"))

    def test_the_help_says_the_rules_in_plain_words(self):
        text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", self.alice.get("/help").text))
        for words in ("15 minutes", "Back to back", "Cancel", "My bookings", "blocks a time", "clocks change"):
            self.assertIn(words, text)


class DayView(Form):
    def day(self, text="2026-12-16", c=None, extra=""):
        return self.page(c, query=f"?day={text}{extra}")

    def test_one_day_is_one_column_for_a_phone(self):
        days, rows, _ = calendar(self.day())
        self.assertEqual([d["_text"].strip() for d in days], ["Wed 16"])
        self.assertEqual(len(rows), 52)
        page = self.day()
        self.assertIn("Wed 16 Dec 2026", page)
        self.assertNotIn("week of", page)
        self.assertIn("Bookings on this day", page)

    def test_only_that_days_bookings_show(self):
        self.book("bob", "2026-12-15T10:00", "2026-12-15T11:00", note="tuesday")
        self.book("bob", "2026-12-16T10:00", "2026-12-16T11:00", note="wednesday")
        page = self.day()
        self.assertEqual(len(self.cells(page)), 1)
        self.assertIn("wednesday", page)
        self.assertNotIn("tuesday", page)
        self.assertEqual(len(tags(page, "tr", class_="item")), 1)
        self.assertIn("No bookings on this day", self.day("2026-12-17"))

    def test_a_booking_over_midnight_is_cut_at_the_day_and_says_it_goes_on(self):
        self.book("bob", "2026-12-15T22:00", "2026-12-16T02:00")
        [cell] = self.cells(self.day("2026-12-16", extra="&full=1"))
        self.assertEqual((self.at(cell, True), cell["span"]), ((0, 0), 8))
        self.assertIn("from Tue 15 Dec 22:00", cell["_text"])
        self.assertEqual(len(tags(self.day("2026-12-16"), "tr", class_="item")), 1)                      # and it is in this day's list

    def test_the_links_go_to_the_day_before_today_the_day_after_and_back_to_the_week(self):
        page = self.day(extra="&full=1")
        self.assertTrue(tags(page, "a", class_="prev", href=f"/r/{self.kit}/book?day=2026-12-15&full=1"))
        self.assertTrue(tags(page, "a", class_="next", href=f"/r/{self.kit}/book?day=2026-12-17&full=1"))
        self.assertTrue(tags(page, "a", class_="today", href=f"/r/{self.kit}/book?day=2026-12-14&full=1"))
        self.assertTrue(tags(page, "a", class_="weekview", href=f"/r/{self.kit}/book?week=2026-12-16&full=1"))
        self.assertTrue(tags(self.day(), "a", class_="calview", href=f"/r/{self.kit}/book?day=2026-12-16&full=1"))        # whole day, same day

    def test_the_week_has_a_link_to_every_day_and_one_to_the_day_view(self):
        page = self.page()
        self.assertEqual([t["href"] for t in tags(page, "a", class_="dayview")], [f"/r/{self.kit}/book?day=2026-12-{d}" for d in range(14, 21)])
        self.assertEqual([t["href"] for t in tags(self.page(query="?week=2026-12-21&full=1"), "a", class_="dayview")][:1], [f"/r/{self.kit}/book?day=2026-12-21&full=1"])
        self.assertTrue(tags(page, "a", class_="oneday", href=f"/r/{self.kit}/book?day=2026-12-14"))                     # today, since it is in this week
        self.assertTrue(tags(self.page(query="?week=2026-12-21"), "a", class_="oneday", href=f"/r/{self.kit}/book?day=2026-12-21"))

    def test_what_is_not_a_date_shows_the_week(self):
        for bad in ("garbage", "", "9999-12-31", "2026-02-30"):
            self.assertIn("week of 14 Dec 2026", self.page(query=f"?day={bad}"), bad)

    def test_booking_and_cancelling_from_the_day_view_stay_in_it(self):
        page = self.day()
        self.assertEqual([t["value"] for t in tags(form_html(page, "bookform"), "input", name="day")], ["2026-12-16"])
        self.assertEqual(tags(self.page(), "input", name="day"), [])                                                     # the week has none
        r = self.submit(self.alice, "2026-12-15T10:00", "2026-12-15T11:00", day="2026-12-16")
        self.assertEqual(r.headers["location"], f"/r/{self.kit}/book?day=2026-12-15")
        [b] = self.listed()
        page = self.day("2026-12-15")
        self.assertEqual([t["value"] for t in tags(page, "input", name="day") if t.get("type") == "hidden"].count("2026-12-15"), 3)       # the form, the small window and the cancel button
        r = self.post(self.alice, f"/r/{self.kit}/book/{b['id']}/cancel", {"day": "2026-12-15", "full": "1"})
        self.assertEqual(r.headers["location"], f"/r/{self.kit}/book?day=2026-12-15&full=1")

    def test_a_refused_booking_comes_back_to_the_day_view(self):
        self.book("bob", "2026-12-15T10:00", "2026-12-15T11:00")
        r = self.submit(self.alice, "2026-12-15T10:30", "2026-12-15T11:30", day="2026-12-14")
        self.assertEqual(r.status_code, 409)
        self.assertIn("Tue 15 Dec 2026", r.text)
        self.assertEqual(len(calendar(r.text)[0]), 1)

    def test_the_day_view_never_trusts_the_address(self):
        r = self.submit(self.alice, "2026-12-15T10:00", "2026-12-15T11:00", day="javascript:alert(1)")
        self.assertEqual(r.headers["location"], f"/r/{self.kit}/book?week=2026-12-14")


class Script(Week):
    def test_the_page_loads_the_script_from_a_file_and_has_none_inline(self):
        page = self.page()
        self.assertEqual([t.get("defer") is not None for t in tags(page, "script", src="/static/bookings.js")], [True])
        self.assertEqual(re.findall(r"<script(?![^>]*\ssrc=)[^>]*>", page), [])
        r = self.alice.get("/static/bookings.js")
        self.assertEqual(r.status_code, 200)
        self.assertIn("javascript", r.headers["content-type"])

    def test_the_script_fills_in_the_form_from_the_cells_the_server_marks(self):
        js = self.alice.get("/static/bookings.js").text
        for needle in ("td.free", "data-slot", "input[name=start]", "input[name=end]", "mousedown", "mouseup", "Escape"):
            self.assertIn(needle, js)
        self.assertNotRegex(js, r"\beval\(|innerHTML|document\.write")

    def test_without_the_script_the_form_is_all_there_is_to_do(self):
        page = self.page()
        [start] = tags(form_html(page, "bookform"), "input", name="start")
        self.assertIn("required", start)                                                                                  # a plain form, no script needed
        free = [c for c in calendar(page)[2] if "free" in c["class"].split() and "past" not in c["class"].split()]
        self.assertTrue(free and all(c["data-slot"] for c in free))


class PhoneLayout(Week):
    """The calendar and the lists must hold their shape in a narrow window (seen in the phone screenshots)."""

    def css(self):
        return self.alice.get("/static/style.css").text

    def rules(self, selector_part):
        """Every CSS rule whose selector contains the text, as (selector, body)."""
        return [(s, b) for s, b in re.findall(r"([^{}]+)\{([^{}]*)\}", self.css()) if selector_part in s]

    def test_the_height_of_a_row_sits_on_the_row_so_a_row_with_only_a_booking_keeps_it(self):
        """In a day with one column, a row covered by a booking has no free cell to hold it open; the cell height alone lets it shrink."""
        rows = [b for s, b in self.rules("table.cal") if re.search(r"table\.cal(\s+tbody)?\s+tr(?![\w.:])", s.strip())]
        self.assertTrue(any(re.search(r"(?<![-\w])height:\s*1\.25rem", b) for b in rows), rows)

    def phone_rules(self):
        [block] = [line for line in self.css().splitlines() if line.startswith("@media (max-width:640px){.calnav")]
        return block

    def test_in_a_narrow_window_the_list_of_bookings_may_break_its_first_column(self):
        """The "When" column does not break on a wide screen; on a phone it must, or the note and the Cancel button run off the screen."""
        self.assertRegex(self.phone_rules(), r"table\.bklist td:first-child\{[^}]*white-space:\s*normal")

    def test_the_list_never_breaks_on_a_wide_screen(self):
        self.assertTrue(any("white-space:nowrap" in b for s, b in self.rules("table.bklist td:first-child") if not s.startswith("@")))


class OpenOnTheCalendar(Week):
    """In the list of a bookable type, choosing an item opens its calendar; the details are the other tab."""

    def test_the_list_of_a_bookable_type_opens_the_calendar(self):
        page = self.alice.get("/t/kit").text
        self.assertEqual([r["data-href"] for r in tags(page, "tr", data_href=re.compile(r"^/r/"))], [f"/r/{self.kit}/book"])
        self.assertEqual([a["href"] for a in tags(page, "a", class_="rid")], [f"/r/{self.kit}/book"])
        cards = self.alice.get("/t/kit?view=cards").text
        self.assertEqual([a["href"] for a in tags(cards, "a", class_="stretch")], [f"/r/{self.kit}/book"])

    def test_the_calendar_page_has_the_details_one_tab_away(self):
        page = self.page()
        self.assertEqual([a["href"] for a in tags(page, "a") if a["_text"] == "Details"], [f"/r/{self.kit}"])

    def test_other_ways_to_an_item_still_open_its_details(self):
        self.assertEqual(self.alice.get(f"/r/{self.kit}").status_code, 200)
        found = self.alice.get("/?q=Kit").text
        self.assertIn(f'href="/r/{self.kit}"', found)
        self.assertNotIn(f"/r/{self.kit}/book", found)

    def test_a_type_that_cannot_be_booked_lists_as_before(self):
        sid = self.store.create("strain", self.users.get("alice"), "A strain", {})
        page = self.alice.get("/t/strain").text
        self.assertIn(f'data-href="/r/{sid}"', page)
        self.assertNotRegex(page, r"/r/\w+-\d+/book")

    def test_the_personal_collection_of_a_bookable_type_is_not_bookable_and_lists_as_before(self):
        self.store.save_schema("kit", dict(KIT, permissions={"personal": "all"}), self.root)
        r = self.post(self.alice, "/t/kit/new", {"name": "My own kit", "collection": "mine"})
        self.assertEqual(r.status_code, 303, r.text[:200])
        page = self.alice.get("/t/kit?c=mine").text
        self.assertIn("My own kit", page)
        self.assertNotRegex(page, r"/r/\w+-\d+/book")


class ChangeBase(Form):
    def setUp(self):
        super().setUp()
        self.mine = self.book("alice", "2026-12-15T10:00", "2026-12-15T11:00", note="mine")
        self.his = self.book("bob", "2026-12-16T10:00", "2026-12-16T11:00", note="his")
        self.block = self.book("root", "2026-12-17T08:00", "2026-12-17T12:00", note="service", block=True)

    def url(self, b, **query):
        return f"/r/{self.kit}/book/{b['id']}" + ("?" + "&".join(f"{k}={v}" for k, v in query.items()) if query else "")

    def change(self, c, b, start=None, end=None, note=None, **extra):
        return self.post(c, self.url(b), {"start": start or b["start"], "end": end or b["end"], "note": b["note"] if note is None else note, **extra})

    def changeable(self, page):
        """The booked cells that can be clicked to change, with the address they lead to."""
        return {c["_text"].split()[0]: c["data-change"] for c in self.cells(page) if c.get("data-change")}


class Changing(ChangeBase):
    # the calendar and the lists
    def test_a_person_clicks_their_own_entry_on_the_calendar_an_administrator_any(self):
        self.assertEqual(self.changeable(self.page(self.alice, "?week=2026-12-14")), {"You": self.url(self.mine, week="2026-12-14")})
        self.assertEqual(self.changeable(self.page(self.bob, "?week=2026-12-14")), {"You": self.url(self.his, week="2026-12-14")})
        self.assertEqual(len(self.changeable(self.page(self.admin, "?week=2026-12-14"))), 3)             # Alice's, Bob's and the block

    def test_an_entry_that_cannot_be_changed_is_not_a_link(self):
        page = self.page(self.bob, "?week=2026-12-14")
        links = [a["href"] for a in tags(page, "a", class_="change")]
        self.assertEqual(links, [self.url(self.his, week="2026-12-14")])

    def test_the_link_keeps_the_view_the_person_was_in(self):
        self.assertEqual([a["href"] for a in tags(self.page(self.alice, "?day=2026-12-15&full=1"), "a", class_="change")],
                         [self.url(self.mine, week="2026-12-14", full="1", day="2026-12-15")])

    def test_the_lists_have_a_change_link_beside_cancel(self):
        page = self.page(self.alice, "?week=2026-12-14")
        self.assertEqual([a["href"] for a in tags(page, "a", class_="changebtn")], [self.url(self.mine, week="2026-12-14")])
        mine = self.alice.get("/me/bookings").text
        self.assertEqual([a["href"] for a in tags(mine, "a", class_="changebtn")], [self.url(self.mine, **{"from": "me"})])

    def test_the_script_opens_the_change_page_from_a_click_on_the_entry(self):
        js = self.alice.get("/static/bookings.js").text
        for needle in ("td.bk[data-change]", "data-change", "location"):
            self.assertIn(needle, js)

    # the page
    def test_the_change_page_has_the_booking_in_a_form_and_a_way_to_cancel_it(self):
        r = self.alice.get(self.url(self.mine, week="2026-12-14"))
        self.assertEqual(r.status_code, 200)
        page = r.text
        self.assertEqual([tags(page, "input", name=n)[0]["value"] for n in ("start", "end", "note")], ["2026-12-15T10:00", "2026-12-15T11:00", "mine"])
        [form] = tags(page, "form", action=self.url(self.mine), method="post")
        self.assertEqual(tags(page, "input", name="week")[0]["value"], "2026-12-14")
        self.assertTrue(tags(page, "input", name="csrf_token"))
        self.assertEqual([b["_text"] for b in tags(page, "button", class_="primary")], ["Save"])
        self.assertEqual([f["action"] for f in tags(page, "form", class_="cancel")], [self.url(self.mine) + "/cancel"])
        self.assertEqual(re.findall(r"<script(?![^>]*\ssrc=)[^>]*>", page), [])

    def test_nobody_else_gets_to_it_and_what_does_not_exist_is_missing(self):
        self.assertEqual(self.bob.get(self.url(self.mine)).status_code, 403)
        self.assertEqual(self.admin.get(self.url(self.mine)).status_code, 200)
        self.assertEqual(self.alice.get(self.url(self.block)).status_code, 403)
        self.assertEqual(self.alice.get(f"/r/{self.kit}/book/deadbeef").status_code, 404)
        self.assertEqual(self.alice.get(f"/r/KT-99/book/{self.mine['id']}").status_code, 404)

    def test_a_booking_that_has_begun_shows_its_start_but_does_not_let_it_change(self):
        began = bookings.book(self.store, self.users.get("alice"), self.kit, "2026-12-14T08:00", "2026-12-14T11:00", now=dt.datetime(2026, 12, 14, 7, 0))
        page = self.alice.get(self.url(began)).text
        [start] = tags(page, "input", name="start")
        self.assertIn("readonly", start)
        self.assertIn("has begun", page)
        self.assertNotIn("readonly", tags(page, "input", name="end")[0])

    def test_a_cancelled_or_finished_booking_leads_back_to_the_week_with_a_reason(self):
        gone = self.book("alice", "2026-12-18T10:00", "2026-12-18T11:00")
        bookings.cancel(self.store, self.users.get("alice"), self.kit, gone["id"], now=NOW)
        r = self.alice.get(self.url(gone, week="2026-12-14"))
        self.assertEqual((r.status_code, r.headers["location"]), (303, f"/r/{self.kit}/book?week=2026-12-14"))
        self.assertIn("cancelled", self.alice.get(r.headers["location"]).text)

    # saving
    def test_saving_changes_the_booking_in_one_commit_and_shows_the_week_of_its_new_time(self):
        before = self.commits()
        r = self.change(self.alice, self.mine, "2026-12-23T13:00", "2026-12-23T15:30", "moved")
        self.assertEqual((r.status_code, r.headers["location"]), (303, f"/r/{self.kit}/book?week=2026-12-21"))
        self.assertEqual(self.commits(), before + 1)
        self.assertEqual(self.store.git("log", "-1", "--format=%s").strip(), f"{self.kit}: change booking by {self.uid('alice')}")
        page = self.alice.get(r.headers["location"]).text
        self.assertIn("Changed", page)
        self.assertIn("Wed 23 Dec 13:00 to 15:30", page)
        self.assertEqual([b["note"] for b in self.listed() if b["id"] == self.mine["id"]], ["moved"])

    def test_the_view_the_person_came_from_is_kept(self):
        r = self.change(self.alice, self.mine, "2026-12-15T12:00", "2026-12-15T13:00", day="2026-12-15", full="1")
        self.assertEqual(r.headers["location"], f"/r/{self.kit}/book?day=2026-12-15&full=1")
        r = self.change(self.alice, self.mine, "2026-12-15T09:00", "2026-12-15T10:00", **{"from": "me"})
        self.assertEqual(r.headers["location"], "/me/bookings")

    def test_nothing_to_change_says_so_and_commits_nothing(self):
        before = self.commits()
        r = self.change(self.alice, self.mine)
        self.assertEqual(r.status_code, 303)
        self.assertEqual(self.commits(), before)
        self.assertIn("Nothing was changed", self.alice.get(r.headers["location"]).text)

    def test_what_the_rules_refuse_comes_back_on_the_change_page_with_what_was_typed(self):
        for start, end, field, words, code in (("2026-12-15T10:10", "2026-12-15T11:00", "start", "quarter hour", 422),
                                               ("2026-12-15T10:00", "2026-12-15T09:00", "end", "after the start", 422),
                                               ("2026-12-15T10:00", "2026-12-16T10:15", "end", "24 hours", 422),
                                               ("2026-12-16T10:30", "2026-12-16T11:30", None, "booked by Bob", 409)):
            before = self.commits()
            r = self.change(self.alice, self.mine, start, end, "typed")
            self.assertEqual(r.status_code, code, (start, end))
            self.assertEqual([tags(r.text, "input", name=n)[0]["value"] for n in ("start", "end", "note")], [start, end, "typed"])
            self.assertIn(words, r.text)
            self.assertEqual(self.commits(), before)

    def test_only_the_person_or_an_administrator_saves_and_a_csrf_token_is_needed(self):
        before = self.commits()
        self.assertEqual(self.change(self.bob, self.mine, note="x").status_code, 403)
        self.assertEqual(self.change(self.alice, self.block, note="x").status_code, 403)
        r = self.alice.post(self.url(self.mine), data={"start": "2026-12-15T12:00", "end": "2026-12-15T13:00", "note": ""})
        self.assertIn(r.status_code, (400, 403))
        self.assertEqual(self.commits(), before)
        self.assertEqual(self.change(self.admin, self.mine, "2026-12-15T12:00", "2026-12-15T13:00").status_code, 303)

    def test_two_people_cannot_change_into_the_same_time(self):
        r1 = self.change(self.alice, self.mine, "2026-12-19T10:00", "2026-12-19T11:00")
        r2 = self.change(self.bob, self.his, "2026-12-19T10:30", "2026-12-19T11:30")
        self.assertEqual((r1.status_code, r2.status_code), (303, 409))

    def test_during_read_only_maintenance_only_administrators_change(self):
        self.store.read_only = lambda: {"message": "upgrade"}
        self.assertEqual(self.change(self.alice, self.mine, note="x").status_code, 503)
        self.assertEqual(self.change(self.admin, self.mine, note="x").status_code, 303)
        self.assertEqual(self.changeable(self.page(self.alice, "?week=2026-12-14")), {})


class MyBase(Form):
    """My bookings is a calendar of one's own bookings over all items, each item in its own colour, with the list of coming ones below."""
    def setUp(self):
        super().setUp()
        self.two = self.create("root", "kit", name="Kit two")
        self.a1 = self.book("alice", "2026-12-15T10:00", "2026-12-15T11:00", note="one")
        self.a2 = self.book("alice", "2026-12-15T10:30", "2026-12-15T12:00", note="two", rid=self.two)
        self.a3 = self.book("alice", "2026-12-17T14:00", "2026-12-17T15:00", note="three")
        self.old = bookings.book(self.store, self.users.get("alice"), self.kit, "2026-12-09T10:00", "2026-12-09T11:00", note="past", now=dt.datetime(2026, 12, 1, 9, 0))
        self.book("bob", "2026-12-16T10:00", "2026-12-16T11:00", note="not hers")
        self.book("root", "2026-12-18T10:00", "2026-12-18T11:00", note="service", block=True)

    def mine(self, c=None, query=""):
        r = (c or self.alice).get("/me/bookings" + query)
        self.assertEqual(r.status_code, 200, r.text[:200])
        return r.text

    def notes(self, page):
        return [c["_text"].strip() for c in self.cells(page)]


class MyCalendar(MyBase):
    def test_the_page_is_a_week_of_my_bookings_and_of_nobody_elses(self):
        page = self.mine()
        days, _, placed = calendar(page)
        self.assertEqual(len(days), 7)
        self.assertEqual(sorted(t.split()[-1] for t in self.notes(page)), ["one", "three", "two"])
        self.assertNotIn("not hers", page)
        self.assertNotIn("service", page.split("Coming up")[0])
        self.assertEqual(self.notes(self.mine(self.bob))[0].split()[-1], "hers")

    def test_each_item_has_its_own_colour_and_keeps_it_from_week_to_week(self):
        hues = {c["_text"].split()[-1]: c["data-hue"] for c in self.cells(self.mine())}
        self.assertNotEqual(hues["one"], hues["two"])
        self.assertEqual(hues["one"], hues["three"])
        before = {c["_text"].split()[-1]: c["data-hue"] for c in self.cells(self.mine(query="?week=2026-12-07"))}
        self.assertEqual(before, {"past": hues["one"]})

    def test_the_legend_names_the_items_in_the_week_with_their_colours(self):
        page = self.mine()
        legend = tags(page, "li", class_="legend")
        self.assertEqual([(li["data-hue"], li["_text"].strip()) for li in legend], [(self.cells(page)[0]["data-hue"], f"{self.kit} Kit one"),
                                                                                     (self.cells(page)[1]["data-hue"], f"{self.two} Kit two")])
        self.assertEqual([a["href"] for a in tags(page, "a", class_="legendlink")], [f"/r/{self.kit}/book?week=2026-12-14", f"/r/{self.two}/book?week=2026-12-14"])

    def test_bookings_at_the_same_time_stand_side_by_side(self):
        days, _, placed = calendar(self.mine())
        self.assertEqual([h.get("colspan", "1") for h in days], ["1", "2", "1", "1", "1", "1", "1"])
        tuesday = [c for c in placed if "bk" in c["class"].split() and c["day"] == 1]
        self.assertEqual(len(tuesday), 2)
        self.assertEqual(len({c["col"] for c in tuesday}), 2)

    def test_the_week_the_day_and_the_hours_can_be_moved(self):
        page = self.mine(query="?week=2026-12-21")
        self.assertEqual(self.notes(page), [])
        self.assertIn("No bookings this week", page)
        self.assertEqual(tags(page, "li", class_="legend"), [])
        self.assertEqual([a["href"] for a in tags(page, "a", class_="prev")], ["/me/bookings?week=2026-12-14"])
        self.assertEqual([a["href"] for a in tags(page, "a", class_="next")], ["/me/bookings?week=2026-12-28"])
        one = self.mine(query="?day=2026-12-15")
        days, _, _ = calendar(one)
        self.assertEqual([h.get("colspan", "1") for h in days], ["2"])
        self.assertEqual(sorted(t.split()[-1] for t in self.notes(one)), ["one", "two"])
        self.assertTrue(tags(self.mine(query="?full=1"), "a", class_="calview"))

    def test_an_entry_that_can_still_be_changed_leads_to_the_page_for_it_and_back_to_the_week(self):
        page = self.mine()
        links = sorted(a["href"] for a in tags(page, "a", class_="change"))
        self.assertEqual(links, sorted(f"/r/{rid}/book/{b['id']}?from=me&week=2026-12-14" for rid, b in ((self.kit, self.a1), (self.two, self.a2), (self.kit, self.a3))))
        self.assertEqual([a["href"] for a in tags(self.mine(query="?week=2026-12-07"), "a", class_="change")], [])        # it has ended
        r = self.post(self.alice, f"/r/{self.kit}/book/{self.a1['id']}", {"start": "2026-12-19T12:00", "end": "2026-12-19T13:00", "return": "from=me&week=2026-12-14"})
        self.assertEqual((r.status_code, r.headers["location"]), (303, "/me/bookings?week=2026-12-14"))
        r = self.post(self.alice, f"/r/{self.kit}/book/{self.a3['id']}/cancel", {"return": "from=me&week=2026-12-14&full=1"})
        self.assertEqual(r.headers["location"], "/me/bookings?week=2026-12-14&full=1")

    def test_the_list_of_coming_bookings_is_still_below_the_calendar(self):
        page = self.mine()
        self.assertEqual(len(tags(page, "tr", class_="item")), 3)
        self.assertLess(page.index("<table class=\"cal\""), page.index("Coming up"))

    def test_nothing_of_an_item_the_person_cannot_see_not_even_its_colour_or_name(self):
        hidden = self.create("root", "kit", name="Hidden kit")
        self.book("bob", "2026-12-15T10:00", "2026-12-15T11:00", note="SECRETNOTE", rid=hidden)
        self.assertIn("Hidden kit", self.mine(self.bob))
        self.store.set_archived(hidden, self.users.get("root"), True)
        page = self.mine(self.bob)
        self.assertNotIn("SECRETNOTE", page)
        self.assertNotIn("Hidden kit", page)

    def test_it_is_clean_html_with_no_inline_style_or_script(self):
        page = self.mine()
        self.assertNotRegex(page, r"\sstyle=")
        self.assertEqual(re.findall(r"<script(?![^>]*\ssrc=)[^>]*>", page), [])


class Popover(ChangeBase):
    """Click an entry: a small window next to it has From, To and a cancel button. The change page stays for what has no script."""
    def pop(self, page):
        found = re.search(r'(?s)<div id="bookpop".*?\n</div>', page)
        return found.group(0) if found else ""

    def test_the_week_has_one_small_window_with_from_to_save_and_cancel(self):
        pop = self.pop(self.page(self.alice, "?week=2026-12-14"))
        self.assertIn("hidden", re.match(r"<div[^>]*>", pop).group(0))
        mine = form_html(pop, "popchange") + form_html(pop, "popcancel")                      # the part that changes a booking
        self.assertEqual(sorted(t["name"] for t in tags(mine, "input")), sorted(["csrf_token", "return", "start", "end", "csrf_token", "return"]))
        self.assertEqual([b["_text"] for b in tags(mine, "button")], ["Save", "Cancel booking"])
        [cancel] = tags(pop, "form", class_="popcancel")
        self.assertEqual(cancel["data-confirm"], "Cancel this booking?")
        self.assertEqual([t["type"] for t in tags(form_html(pop, "popchange"), "input", name="start")], ["datetime-local"])
        self.assertEqual(tags(mine, "input", name="note"), [])

    def test_the_window_has_a_part_to_book_with_from_to_and_a_note(self):
        pop = self.pop(self.page(self.alice, "?week=2026-12-14"))
        [form] = tags(pop, "form", class_="popnew")
        self.assertEqual((form["action"], form["method"]), (f"/r/{self.kit}/book", "post"))
        part = form_html(pop, "popnew")
        self.assertEqual(sorted(t["name"] for t in tags(part, "input")), ["csrf_token", "end", "note", "start"])
        self.assertEqual([b["_text"] for b in tags(part, "button")], ["Book"])
        self.assertEqual(tags(part, "select"), [])                                                       # the item is the page's
        self.assertEqual(tags(part, "input", name="note")[0]["maxlength"], "200")

    def test_the_booking_part_keeps_the_view_it_is_opened_in(self):
        self.assertEqual([t["name"] for t in tags(form_html(self.pop(self.page(self.alice, "?week=2026-12-14&full=1")), "popnew"), "input", type="hidden")], ["csrf_token", "full"])
        self.assertEqual([t["name"] for t in tags(form_html(self.pop(self.page(self.alice, "?day=2026-12-15")), "popnew"), "input", type="hidden")], ["csrf_token", "day"])

    def test_the_booking_part_sent_as_the_script_sends_it_books_and_comes_back_to_the_week(self):
        part = form_html(self.pop(self.page(self.alice, "?week=2026-12-14")), "popnew")
        token = tags(part, "input", name="csrf_token")[0]["value"]
        self.assertGreater(len(token), 10)
        r = self.alice.post(f"/r/{self.kit}/book", data={"csrf_token": token, "start": "2026-12-22T10:00", "end": "2026-12-22T11:00", "note": "from the window"})
        self.assertEqual((r.status_code, r.headers["location"]), (303, f"/r/{self.kit}/book?week=2026-12-21"))
        self.assertEqual([b["note"] for b in self.listed() if b["start"] == "2026-12-22T10:00"], ["from the window"])
        r = self.alice.post(f"/r/{self.kit}/book", data={"csrf_token": token, "start": "2026-12-15T10:30", "end": "2026-12-15T11:30", "note": "taken"})
        self.assertEqual(r.status_code, 409)                                                                # what is refused shows on the page, with what was typed
        self.assertEqual(tags(r.text, "input", name="note")[0]["value"], "taken")

    def test_the_forms_of_the_window_carry_a_real_token_and_work_when_sent_as_they_are(self):
        """What the script does is fill in the action, From and To; the token and the view come from the page. Sent like that they must be accepted."""
        for page in (self.page(self.alice, "?week=2026-12-14"), self.alice.get("/me/bookings").text):
            pop = self.pop(page)
            tokens = {t["value"] for t in tags(pop, "input", name="csrf_token")}
            self.assertEqual(len(tokens), 1)
            [token] = tokens
            self.assertGreater(len(token), 10)
            [view] = {t["value"] for t in tags(pop, "input", name="return")}
            change = self.alice.post(self.url(self.mine), data={"csrf_token": token, "return": view, "start": "2026-12-15T12:00", "end": "2026-12-15T13:00"})
            self.assertEqual(change.status_code, 303, change.text[:200])
            cancel = self.alice.post(self.url(self.mine) + "/cancel", data={"csrf_token": token, "return": view})
            self.assertEqual(cancel.status_code, 303, cancel.text[:200])
            self.mine = self.book("alice", "2026-12-15T10:00", "2026-12-15T11:00", note="mine")                      # for the next page

    def test_the_window_remembers_the_view_to_come_back_to(self):
        for query, want in (("?week=2026-12-14", "week=2026-12-14"), ("?week=2026-12-14&full=1", "week=2026-12-14&full=1"),
                            ("?day=2026-12-15", "week=2026-12-14&day=2026-12-15")):
            pop = self.pop(self.page(self.alice, query))
            self.assertEqual({t["value"] for t in tags(pop, "input", name="return")}, {want}, query)
        mine = self.alice.get("/me/bookings").text
        self.assertEqual({t["value"] for t in tags(self.pop(mine), "input", name="return")}, {"from=me&week=2026-12-14"})

    def test_a_week_with_nothing_to_change_has_only_the_part_that_books(self):
        pop = self.pop(self.page(self.alice, "?week=2026-12-21"))
        self.assertEqual(tags(pop, "form", class_="popchange"), [])
        self.assertTrue(tags(pop, "form", class_="popnew"))

    def test_there_is_no_window_where_nothing_can_be_changed_or_booked(self):
        self.store.read_only = lambda: {"message": "upgrade"}
        self.assertEqual(self.pop(self.page(self.alice, "?week=2026-12-14")), "")
        self.store.read_only = lambda: None
        self.store.save_schema("kit", dict(KIT, bookable=dict(KIT["bookable"], who="admin")), self.root)
        self.assertEqual(self.pop(self.page(self.bob, "?week=2026-12-21")), "")
        self.assertTrue(tags(self.pop(self.page(self.admin, "?week=2026-12-21")), "form", class_="popnew"))

    def test_an_entry_carries_what_the_window_shows(self):
        cell = next(c for c in self.cells(self.page(self.alice, "?week=2026-12-14")) if c.get("data-id") == self.mine["id"])
        self.assertEqual((cell["data-rid"], cell["data-start"], cell["data-end"], cell["data-note"]), (self.kit, "2026-12-15T10:00", "2026-12-15T11:00", "mine"))
        self.assertNotIn("data-begun", cell)

    def test_an_entry_that_has_begun_says_so_so_its_start_stays(self):
        began = bookings.book(self.store, self.users.get("alice"), self.kit, "2026-12-14T08:00", "2026-12-14T11:00", now=dt.datetime(2026, 12, 14, 7, 0))
        cell = next(c for c in self.cells(self.page(self.alice, "?week=2026-12-14")) if c.get("data-id") == began["id"])
        self.assertEqual(cell.get("data-begun"), "1")

    def test_saving_without_a_note_field_keeps_the_note(self):
        r = self.post(self.alice, self.url(self.mine), {"start": "2026-12-15T12:00", "end": "2026-12-15T13:00", "return": "week=2026-12-14"})
        self.assertEqual(r.status_code, 303)
        self.assertEqual([b["note"] for b in self.listed() if b["id"] == self.mine["id"]], ["mine"])
        r = self.post(self.alice, self.url(self.mine), {"start": "2026-12-15T12:00", "end": "2026-12-15T13:00", "note": "", "return": "week=2026-12-14"})
        self.assertEqual([b["note"] for b in self.listed() if b["id"] == self.mine["id"]], [""])                     # a field that is there is obeyed

    def test_the_window_comes_back_to_the_view_it_was_opened_in_after_saving_and_cancelling(self):
        r = self.post(self.alice, self.url(self.mine), {"start": "2026-12-15T12:00", "end": "2026-12-15T13:00", "return": "week=2026-12-14&full=1"})
        self.assertEqual(r.headers["location"], f"/r/{self.kit}/book?week=2026-12-14&full=1")
        r = self.post(self.alice, self.url(self.mine) + "/cancel", {"return": "week=2026-12-14&day=2026-12-15"})
        self.assertEqual(r.headers["location"], f"/r/{self.kit}/book?day=2026-12-15")

    def test_a_return_that_is_not_ours_is_not_followed(self):
        for bad in ("from=https://example.org/", "week=https://example.org/&day=//x", "x=/etc"):
            r = self.post(self.alice, self.url(self.mine) + "/cancel", {"return": bad})
            self.assertTrue(r.headers["location"].startswith(f"/r/{self.kit}/book"), bad)

    def test_the_script_opens_the_window_next_to_the_entry_and_closes_it_again(self):
        js = self.alice.get("/static/bookings.js").text
        for needle in ("bookpop", "data-start", "data-end", "data-begun", "popchange", "popcancel", "Escape", "getBoundingClientRect"):
            self.assertIn(needle, js)
        self.assertNotRegex(js, r"\beval\(|innerHTML|document\.write|setAttribute\(.style")

    def test_a_button_in_the_window_that_cannot_be_pressed_is_grey_and_does_not_look_pressable(self):
        css = self.alice.get("/static/style.css").text
        self.assertRegex(css, r"#bookpop button:disabled(?:,#bookpop button:disabled:hover)?\{[^}]*background:var\(--hover\)[^}]*color:var\(--muted\)[^}]*cursor:not-allowed")
        self.assertIn("filter:none", re.search(r"#bookpop button:disabled[^{]*\{[^}]*\}", css).group(0))                    # no darkening on hover

    def test_the_window_is_placed_beside_the_entry_on_a_wide_screen_and_at_the_bottom_on_a_phone(self):
        css = self.alice.get("/static/style.css").text
        self.assertRegex(css, r"#bookpop\{[^}]*position:absolute")
        [phone] = [line for line in css.splitlines() if line.startswith("@media (max-width:640px){.calnav")]
        self.assertRegex(phone, r"#bookpop\{[^}]*position:fixed")


class BookFromMine(MyBase):
    """On My bookings a click on the free calendar opens a small window with the item to choose, From and To; the booking is made at /me/bookings."""
    def pop(self, page):
        found = re.search(r'(?s)<div id="bookpop".*?\n</div>', page)
        return found.group(0) if found else ""

    def book_from_mine(self, c, item, start, end, **extra):
        return self.post(c, "/me/bookings", {"item": item, "start": start, "end": end, "return": "from=me&week=2026-12-14", **extra})

    def test_the_window_has_a_list_of_the_items_that_can_be_booked_from_and_to(self):
        pop = self.pop(self.mine())
        [form] = tags(pop, "form", class_="popnew")
        self.assertEqual(form["action"], "/me/bookings")
        self.assertEqual([(o["value"], o["_text"]) for o in tags(pop, "option")], [("", "Choose an item"), (self.kit, f"{self.kit} Kit one"), (self.two, f"{self.two} Kit two")])
        self.assertEqual(sorted(t["name"] for t in tags(form_html(pop, "popnew"), "input")), ["csrf_token", "end", "note", "return", "start"])
        self.assertIn("Book", [b["_text"] for b in tags(form_html(pop, "popnew"), "button")])
        self.assertEqual(len({t["value"] for t in tags(pop, "input", name="csrf_token")}), 1)
        self.assertGreater(len(tags(pop, "input", name="csrf_token")[0]["value"]), 10)

    def test_the_window_is_there_in_a_week_with_no_bookings_and_for_someone_with_none(self):
        self.assertTrue(tags(self.pop(self.mine(query="?week=2027-01-04")), "form", class_="popnew"))
        self.assertTrue(tags(self.pop(self.mine(self.admin)), "form", class_="popnew"))                      # the administrator has no bookings of their own

    def test_only_what_the_person_may_book_is_in_the_list(self):
        hidden = self.create("root", "kit", name="Hidden kit")
        self.store.set_archived(hidden, self.users.get("root"), True)
        self.store.save_schema("vault", dict(KIT, name="Vault", prefix="VT", permissions={"read": "admin"}), self.root, create=True)
        self.create("root", "vault", name="Vault one")
        values = [o["value"] for o in tags(self.pop(self.mine(self.bob)), "option") if o["value"]]
        self.assertEqual(values, [self.kit, self.two])

    def test_where_nothing_can_be_booked_there_is_no_booking_part_in_the_window(self):
        self.store.save_schema("kit", dict(KIT, bookable=dict(KIT["bookable"], who="admin")), self.root)
        self.assertEqual(tags(self.pop(self.mine(self.bob)), "form", class_="popnew"), [])
        self.assertTrue(tags(self.pop(self.mine(self.admin)), "form", class_="popnew"))

    def test_the_free_cells_can_be_clicked_and_the_ones_in_the_past_cannot(self):
        _, _, placed = calendar(self.mine())
        free = [c for c in placed if "free" in c["class"].split()]
        slots = {c["data-slot"] for c in free if "data-slot" in c}
        self.assertIn("2026-12-16T10:00", slots)
        self.assertNotIn("2026-12-14T07:00", {c["data-slot"] for c in free if "data-slot" in c and "past" not in c["class"].split()})
        self.assertTrue(all("data-slot" in c for c in free))

    def test_the_part_on_the_page_of_an_item_has_no_such_list(self):
        self.assertEqual(tags(form_html(self.pop(self.page(self.alice, "?week=2026-12-14")), "popnew"), "select"), [])

    def test_the_window_has_a_note_and_it_is_saved_with_the_booking(self):
        part = form_html(self.pop(self.mine()), "popnew")
        self.assertEqual(tags(part, "input", name="note")[0]["maxlength"], "200")
        self.book_from_mine(self.alice, self.two, "2026-12-22T10:00", "2026-12-22T11:00", note="  a   note  ")
        self.assertEqual([b["note"] for b in self.listed(rid=self.two) if b["start"] == "2026-12-22T10:00"], ["a note"])
        before = self.commits()
        r = self.book_from_mine(self.alice, self.two, "2026-12-23T10:00", "2026-12-23T11:00", note="x" * 201)
        self.assertIn("Note: the note can be 200 characters at most", self.alice.get(r.headers["location"]).text)
        self.assertEqual(self.commits(), before)

    def test_booking_makes_the_booking_for_that_item_and_comes_back_to_the_week_of_it(self):
        before = self.commits()
        r = self.book_from_mine(self.alice, self.two, "2026-12-22T10:00", "2026-12-22T11:30")
        self.assertEqual((r.status_code, r.headers["location"]), (303, "/me/bookings?week=2026-12-21"))
        self.assertEqual(self.commits(), before + 1)
        self.assertEqual(self.store.git("log", "-1", "--format=%s").strip(), f"{self.two}: book by {self.uid('alice')}")
        [b] = [b for b in self.listed(rid=self.two) if b["start"] == "2026-12-22T10:00"]
        self.assertEqual((b["by"], b["end"], b["note"]), (self.uid("alice"), "2026-12-22T11:30", ""))
        page = self.alice.get(r.headers["location"]).text
        self.assertIn("Booked", page)
        self.assertIn(f"{self.two} Kit two", " ".join(self.notes(page)))

    def test_the_whole_day_and_the_day_view_are_kept(self):
        r = self.book_from_mine(self.alice, self.kit, "2026-12-22T10:00", "2026-12-22T11:00", **{"return": "from=me&week=2026-12-14&full=1"})
        self.assertEqual(r.headers["location"], "/me/bookings?week=2026-12-21&full=1")
        r = self.book_from_mine(self.alice, self.kit, "2026-12-23T10:00", "2026-12-23T11:00", **{"return": "from=me&week=2026-12-14&day=2026-12-15"})
        self.assertEqual(r.headers["location"], "/me/bookings?day=2026-12-23")

    def test_what_the_rules_refuse_is_said_on_the_page_it_comes_back_to_and_nothing_is_saved(self):
        for item, start, end, words in ((self.kit, "2026-12-13T10:00", "2026-12-13T11:00", "From: that time has passed"),
                                        (self.kit, "2026-12-22T10:10", "2026-12-22T11:00", "From:"),
                                        (self.kit, "2026-12-22T10:00", "2026-12-22T09:00", "To: the end must be after the start"),
                                        (self.kit, "2026-12-16T10:30", "2026-12-16T11:30", "booked by Bob")):
            before = self.commits()
            r = self.book_from_mine(self.alice, item, start, end)
            self.assertEqual((r.status_code, r.headers["location"]), (303, "/me/bookings?week=2026-12-14"), (start, end))
            self.assertIn(words, self.alice.get(r.headers["location"]).text)
            self.assertEqual(self.commits(), before)

    def test_what_the_person_may_not_book_is_refused_and_what_they_may_not_see_is_missing(self):
        hidden = self.create("root", "kit", name="Hidden kit")
        self.store.set_archived(hidden, self.users.get("root"), True)
        before = self.commits()
        for item in (hidden, "KT-99", ""):
            self.assertEqual(self.book_from_mine(self.bob, item, "2026-12-22T10:00", "2026-12-22T11:00").status_code, 404, item)
        self.assertEqual(self.commits(), before)
        self.store.save_schema("kit", dict(KIT, bookable=dict(KIT["bookable"], who="admin")), self.root)
        before = self.commits()
        self.assertEqual(self.book_from_mine(self.bob, self.kit, "2026-12-22T10:00", "2026-12-22T11:00").status_code, 403)
        self.assertEqual(self.commits(), before)

    def test_it_needs_a_sign_in_and_a_token(self):
        self.assertEqual(self.post(self.client(), "/me/bookings", {"item": self.kit}, anon=True).status_code, 303)
        r = self.alice.post("/me/bookings", data={"item": self.kit, "start": "2026-12-22T10:00", "end": "2026-12-22T11:00"})
        self.assertIn(r.status_code, (400, 403))

    def test_during_read_only_maintenance_only_administrators_book(self):
        self.store.read_only = lambda: {"message": "upgrade"}
        before = self.commits()
        r = self.book_from_mine(self.alice, self.kit, "2026-12-22T10:00", "2026-12-22T11:00")
        self.assertEqual(r.status_code, 303)
        self.assertEqual(self.commits(), before)
        self.assertEqual(self.book_from_mine(self.admin, self.kit, "2026-12-22T10:00", "2026-12-22T11:00").status_code, 303)

    def test_the_script_opens_the_booking_part_from_a_click_or_a_drag_on_the_free_calendar(self):
        js = self.alice.get("/static/bookings.js").text
        for needle in ("popnew", "data-slot", "select[name=item]"):
            self.assertIn(needle, js)


def form_html(html, cls):
    """The text of the form with this class inside a piece of page."""
    found = re.search(rf'(?s)<form[^>]*class="[^"]*\b{cls}\b[^"]*".*?</form>', html)
    return found.group(0) if found else ""


class PickColour(MyBase):
    """What is picked on the calendar has the colour of the person who picks: the same as their own entries."""
    def body_hue(self, page):
        found = re.search(r'<tbody[^>]*data-hue="(\d+)"', page)
        return found.group(1) if found else None

    def test_the_free_part_of_the_calendar_has_the_colour_of_the_person_on_the_page_of_an_item(self):
        for who, name in ((self.alice, "alice"), (self.bob, "bob")):
            page = self.page(who, "?week=2026-12-14")
            self.assertEqual(self.body_hue(page), str(person_hue(self.users, self.uid(name))), name)
        mine = next(c for c in self.cells(self.page(self.alice, "?week=2026-12-14")) if c["_text"].startswith("You"))
        self.assertEqual(mine["data-hue"], self.body_hue(self.page(self.alice, "?week=2026-12-14")))

    def test_and_on_my_bookings(self):
        self.assertEqual(self.body_hue(self.mine()), str(person_hue(self.users, self.uid("alice"))))
        self.assertEqual(self.body_hue(self.mine(self.bob)), str(person_hue(self.users, self.uid("bob"))))

    def test_what_is_picked_takes_the_colour_of_the_calendar_it_is_in(self):
        css = self.alice.get("/static/style.css").text
        self.assertRegex(css, r"td\.free\.pick\{[^}]*background:var\(--c-soft\)[^}]*outline:1px solid var\(--c\)")


class WhoIsWho(Week):
    """The calendar of an item says who has which colour."""
    def setUp(self):
        super().setUp()
        self.book("alice", "2026-12-15T10:00", "2026-12-15T11:00")
        self.book("alice", "2026-12-17T10:00", "2026-12-17T11:00")
        self.book("bob", "2026-12-16T10:00", "2026-12-16T11:00")
        self.book("root", "2026-12-18T08:00", "2026-12-18T12:00", note="service", block=True)

    def people(self, page):
        return [(li["data-hue"], li["_text"].strip()) for li in tags(page, "li", class_="person")]

    def uid(self, name):
        return self.users.get(name)["uid"]

    def test_the_people_with_a_booking_in_the_week_are_named_with_their_colour_you_first(self):
        page = self.page(self.alice, "?week=2026-12-14")
        want = [(str(person_hue(self.users, self.uid("alice"))), "You"), (str(person_hue(self.users, self.uid("bob"))), self.users.get("bob")["name"])]
        self.assertEqual(self.people(page), want)
        self.assertEqual(self.people(self.page(self.bob, "?week=2026-12-14"))[0][1], "You")

    def test_each_person_is_named_once_and_a_block_is_not_a_person(self):
        names = [n for _, n in self.people(self.page(self.admin, "?week=2026-12-14"))]
        self.assertEqual(sorted(names), sorted([self.users.get("alice")["name"], self.users.get("bob")["name"]]))
        self.assertNotIn("service", " ".join(names))

    def test_the_colour_in_the_legend_is_the_colour_of_the_entries(self):
        page = self.page(self.alice, "?week=2026-12-14")
        legend = dict((name, hue) for hue, name in self.people(page))
        entries = {c["_text"].split()[0]: c["data-hue"] for c in self.cells(page) if "data-hue" in c}
        self.assertEqual(entries["You"], legend["You"])
        self.assertEqual(entries[self.users.get("bob")["name"].split()[0]], legend[self.users.get("bob")["name"]])

    def test_a_week_with_nobody_has_no_legend_and_a_day_names_only_its_people(self):
        self.assertEqual(self.people(self.page(self.alice, "?week=2026-12-21")), [])
        self.assertEqual([n for _, n in self.people(self.page(self.alice, "?day=2026-12-16"))], [self.users.get("bob")["name"]])

    def test_the_legend_is_plain_text_without_a_link_or_style(self):
        page = self.page(self.alice, "?week=2026-12-14")
        self.assertEqual(tags(page, "a", class_="legendlink"), [])
        self.assertNotRegex(page, r"\sstyle=")


class Overlap(MyBase):
    """Before the booking is made the window says what is in the way: GET /me/bookings/check answers with a sentence, or with nothing."""
    def check(self, c, item, start, end):
        r = c.get("/me/bookings/check", params={"item": item, "start": start, "end": end})
        return r

    def message(self, c, item, start, end):
        r = self.check(c, item, start, end)
        self.assertEqual(r.status_code, 200, r.text[:200])
        self.assertIn("json", r.headers["content-type"])
        return r.json()["message"]

    def test_it_says_who_has_the_time_and_when(self):
        said = self.message(self.bob, self.kit, "2026-12-15T10:30", "2026-12-15T11:30")
        self.assertIn(f"{self.kit} Kit one is already booked by {self.users.get('alice')['name']}", said)
        self.assertIn("Tue 15 Dec 10:00 to 11:00", said)

    def test_one_that_is_in_the_way_is_you_when_it_is_the_persons_own(self):
        self.assertIn("booked by You", self.message(self.alice, self.kit, "2026-12-15T10:30", "2026-12-15T11:30"))

    def test_nothing_in_the_way_nothing_is_said(self):
        self.assertEqual(self.message(self.bob, self.kit, "2026-12-15T12:00", "2026-12-15T13:00"), "")
        self.assertEqual(self.message(self.bob, self.kit, "2026-12-15T09:00", "2026-12-15T10:00"), "")        # it ends where the other begins
        self.assertEqual(self.message(self.bob, self.kit, "2026-12-15T11:00", "2026-12-15T12:00"), "")        # it begins where the other ends

    def test_every_booking_in_the_way_is_named(self):
        self.book("bob", "2026-12-15T12:00", "2026-12-15T13:00", note="b")
        said = self.message(self.alice, self.kit, "2026-12-15T10:30", "2026-12-15T12:30")
        self.assertEqual(said.count("already"), 2)
        self.assertIn("Tue 15 Dec 12:00 to 13:00", said)

    def test_a_block_is_called_a_block_with_its_reason(self):
        self.assertIn("blocked (service)", self.message(self.bob, self.kit, "2026-12-18T10:30", "2026-12-18T11:30"))

    def test_a_cancelled_booking_is_not_in_the_way(self):
        bookings.cancel(self.store, self.users.get("alice"), self.kit, self.a1["id"], now=NOW)
        self.assertEqual(self.message(self.bob, self.kit, "2026-12-15T10:30", "2026-12-15T11:30"), "")

    def test_other_items_do_not_count(self):
        self.assertIn("Kit two", self.message(self.bob, self.two, "2026-12-15T11:00", "2026-12-15T11:30"))
        self.assertEqual(self.message(self.bob, self.two, "2026-12-16T10:00", "2026-12-16T11:00"), "")

    def test_a_time_that_is_not_a_time_is_nothing_to_say(self):
        for start, end in (("", ""), ("soon", "later"), ("2026-12-15T11:00", "2026-12-15T10:00")):
            self.assertEqual(self.message(self.bob, self.kit, start, end), "", (start, end))
        self.assertIn("already booked", self.message(self.bob, self.kit, "2026-12-15T10:10", "2026-12-15T11:00"))           # in the way, though not on the quarter

    def test_what_the_person_cannot_see_is_missing_and_it_needs_a_sign_in(self):
        hidden = self.create("root", "kit", name="Hidden kit")
        self.store.set_archived(hidden, self.users.get("root"), True)
        for item in (hidden, "KT-99", ""):
            self.assertEqual(self.check(self.bob, item, "2026-12-15T10:00", "2026-12-15T11:00").status_code, 404, item)
        sid = self.store.create("strain", self.users.get("alice"), "A strain", {})
        self.assertEqual(self.check(self.bob, sid, "2026-12-15T10:00", "2026-12-15T11:00").status_code, 404)           # not a bookable type
        r = self.client().get("/me/bookings/check", params={"item": self.kit, "start": "2026-12-15T10:00", "end": "2026-12-15T11:00"})
        self.assertEqual(r.status_code, 303)

    def test_asking_changes_nothing(self):
        before = self.commits()
        self.check(self.bob, self.kit, "2026-12-15T10:30", "2026-12-15T11:30")
        self.assertEqual(self.commits(), before)

    def test_the_window_has_a_red_note_that_starts_hidden_and_the_item_page_names_its_item(self):
        part = form_html(self.mine_pop(), "popnew")
        [note] = tags(part, "p", class_="popwarn")
        self.assertIn("hidden", note)
        self.assertEqual(note["role"], "alert")
        self.assertIn("err", note["class"].split())
        self.assertEqual([t.get("data-item") for t in tags(part, "form", class_="popnew")], [None])                       # My bookings: the item is chosen
        item_part = form_html(self.pop_of(self.page(self.alice, "?week=2026-12-14")), "popnew")
        self.assertEqual(tags(item_part, "form", class_="popnew")[0]["data-item"], self.kit)
        self.assertTrue(tags(item_part, "p", class_="popwarn"))

    def mine_pop(self):
        return self.pop_of(self.mine())

    def pop_of(self, page):
        found = re.search(r'(?s)<div id="bookpop".*?\n</div>', page)
        return found.group(0) if found else ""


class HoursShown(MyBase):
    """The script lets a drag go over the hours that are not shown, so the table says which hours it shows."""
    def hours(self, page):
        [t] = tags(page, "table", class_="cal")
        return t.get("data-first"), t.get("data-last")

    def test_the_week_the_day_and_the_whole_day_of_an_item(self):
        self.assertEqual(self.hours(self.page(self.alice, "?week=2026-12-14")), ("7", "20"))
        self.assertEqual(self.hours(self.page(self.alice, "?day=2026-12-15")), ("7", "20"))
        self.assertEqual(self.hours(self.page(self.alice, "?week=2026-12-14&full=1")), ("0", "24"))

    def test_my_bookings_too(self):
        self.assertEqual(self.hours(self.mine()), ("7", "20"))
        self.assertEqual(self.hours(self.mine(query="?full=1")), ("0", "24"))
        self.assertEqual(self.hours(self.mine(query="?day=2026-12-15")), ("7", "20"))
