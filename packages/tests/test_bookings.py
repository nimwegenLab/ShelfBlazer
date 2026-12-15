"""Booking (design section 21): people reserve a record of a type that has a ``bookable`` setting, in steps of 15 minutes.

The core only: ``shelfblazer/bookings.py`` (read, check, write), the rules in ``perms.py`` and the setting in ``schema_edit.py``.
Every rule of the table in section 21.1 has a test here. "Now" is always given to the functions, so no test depends on the clock."""
import datetime as dt, json, os, pathlib, threading, unittest
from unittest import mock

from helpers import ALICE, BOB, ROOT, Base, STRAIN
from shelfblazer import bookings, perms, personal, schema_edit
from shelfblazer.errors import Conflict, Forbidden, NotFound, ReadOnly, StoreError, ValidationError
from shelfblazer.store import Store

RULES = {"max_hours": 24, "days_ahead": 30, "who": "all"}
KIT = {"name": "Kit", "prefix": "KT", "list_columns": ["id", "name"], "bookable": RULES,
       "fields": [{"key": "name", "label": "Name", "type": "text", "required": True}]}
NOW = dt.datetime(2026, 12, 14, 9, 7)            # a Monday, seven minutes into the 09:00 step


def at(text):
    return dt.datetime.fromisoformat(text)


class Booking(Base):
    """A bookable type "kit" with one lab record, KT-1 (made by Alice), and the people of the helpers."""
    def setUp(self):
        super().setUp()
        self.store.save_schema("kit", KIT, ROOT, create=True)
        self.rid = self.store.create("kit", ALICE, "Kit one", {})

    def book(self, who, start, end, note="", block=False, rid=None, now=NOW, store=None):
        return bookings.book(store or self.store, who, rid or self.rid, start, end, note=note, block=block, now=now)

    def rules(self, **rules):
        """Change the booking rules of the type (as the Types page would)."""
        self.store.save_schema("kit", dict(KIT, bookable=dict(RULES, **rules)), ROOT)

    def file(self, month="2026-12", rid=None):
        return pathlib.Path(self.repo, "bookings", rid or self.rid, month + ".json")

    def stored(self, month="2026-12", rid=None):
        return json.loads(self.file(month, rid).read_text(encoding="utf-8"))

    def refused(self, error, fn, *args, **kw):
        with self.assertRaises(error) as cm:
            fn(*args, **kw)
        return cm.exception


class Making(Booking):
    def test_a_booking_is_one_commit_in_a_file_of_the_month_it_starts(self):
        before = self.commits()
        b = self.book(ALICE, "2026-12-14T10:00", "2026-12-14T11:30", note="calibration")
        self.assertEqual(self.commits(), before + 1)
        self.assertEqual(self.head_message(), f"{self.rid}: book by alice")
        self.assertEqual(self.store.git("log", "-1", "--format=%an").strip(), "alice")
        self.assertEqual(self.store.git("status", "--porcelain").strip(), "")
        self.assertEqual(self.stored(), [b])
        self.assertEqual({k: b[k] for k in b if k != "id"}, dict(start="2026-12-14T10:00", end="2026-12-14T11:30", by="alice", note="calibration",
                                                                  block=False, created_at="2026-12-14T09:07:00", cancelled_at=None, cancelled_by=None))
        self.assertRegex(b["id"], r"^[0-9a-f]{8}$")

    def test_the_file_is_that_of_the_month_of_the_start_even_when_the_booking_ends_in_the_next(self):
        self.book(ALICE, "2026-12-31T22:00", "2027-01-01T02:00")
        self.assertEqual(len(self.stored("2026-12")), 1)
        self.assertFalse(self.file("2027-01").exists())

    def test_two_months_make_two_files_and_the_list_reads_both_in_order(self):
        self.book(ALICE, "2027-01-04T10:00", "2027-01-04T11:00")
        self.book(BOB, "2026-12-30T10:00", "2026-12-30T11:00")
        found = bookings.list_bookings(self.store, ALICE, self.rid, "2026-12-01T00:00", "2027-02-01T00:00")
        self.assertEqual([b["start"] for b in found], ["2026-12-30T10:00", "2027-01-04T10:00"])

    def test_a_note_is_one_short_line(self):
        b = self.book(ALICE, "2026-12-14T10:00", "2026-12-14T11:00", note="  line one \r\n line two  ")
        self.assertEqual(b["note"], "line one line two")
        self.assertIn("note", self.refused(ValidationError, self.book, ALICE, "2026-12-14T12:00", "2026-12-14T13:00", note="x" * 201).errors)

    def test_times_can_be_given_as_text_or_as_dates(self):
        b = self.book(ALICE, at("2026-12-14T10:00"), at("2026-12-14T11:00"))
        self.assertEqual((b["start"], b["end"]), ("2026-12-14T10:00", "2026-12-14T11:00"))
        b = self.book(ALICE, "2026-12-14 12:00", "2026-12-14T13:00:00")
        self.assertEqual((b["start"], b["end"]), ("2026-12-14T12:00", "2026-12-14T13:00"))

    def test_text_that_is_no_time_is_refused(self):
        for bad in ("", "tomorrow", "2026-13-01T10:00", "2026-12-14T25:00", None, "2026-12-14T10:00+01:00"):
            e = self.refused(ValidationError, self.book, ALICE, bad, "2026-12-14T11:00")
            self.assertIn("start", e.errors, bad)

    def test_an_item_with_no_bookable_setting_cannot_be_booked(self):
        e = self.refused(NotFound, self.book, ALICE, "2026-12-14T10:00", "2026-12-14T11:00", rid=self.a[0])        # a strain
        self.assertFalse(os.path.exists(os.path.join(self.repo, "bookings")))

    def test_any_type_can_be_bookable_nothing_is_tied_to_a_name(self):
        self.store.save_schema("strain", dict(STRAIN, bookable={}), ROOT)
        self.book(BOB, "2026-12-14T10:00", "2026-12-14T11:00", rid=self.a[0])
        self.assertEqual(len(self.stored(rid=self.a[0])), 1)

    def test_bookings_that_touch_count_as_one_so_two_of_them_cannot_get_round_the_longest(self):
        self.book(ALICE, "2026-12-15T10:00", "2026-12-16T10:00")                                  # 24 hours: the longest
        e = self.refused(ValidationError, self.book, ALICE, "2026-12-16T10:00", "2026-12-16T10:15")
        self.assertIn("24 hours", e.errors["end"])
        self.assertIn("24 hours and 15 minutes", e.errors["end"])                                     # the run it would make
        self.assertEqual(len(self.stored()), 1)

    def test_the_run_is_counted_in_front_of_a_booking_too_and_over_a_chain_of_many(self):
        self.book(ALICE, "2026-12-16T00:00", "2026-12-16T10:00")
        self.book(ALICE, "2026-12-16T10:00", "2026-12-16T20:00")                                  # 20 hours so far, in two
        self.refused(ValidationError, self.book, ALICE, "2026-12-16T20:00", "2026-12-17T01:00")  # behind them: 25 hours
        self.refused(ValidationError, self.book, ALICE, "2026-12-15T19:00", "2026-12-16T00:00")  # in front of them: 25 hours
        self.book(ALICE, "2026-12-16T20:00", "2026-12-17T00:00")                                  # exactly 24 hours is fine
        self.assertEqual(len(self.stored()), 3)

    def test_a_booking_that_fills_the_hole_between_two_joins_them_and_counts_both(self):
        self.book(ALICE, "2026-12-16T00:00", "2026-12-16T12:00")
        self.book(ALICE, "2026-12-16T14:00", "2026-12-17T02:00")
        e = self.refused(ValidationError, self.book, ALICE, "2026-12-16T12:00", "2026-12-16T14:00")  # 26 hours in all
        self.assertIn("end", e.errors)

    def test_a_gap_starts_the_count_again_and_other_people_are_not_counted(self):
        self.book(ALICE, "2026-12-15T10:00", "2026-12-16T10:00")
        self.book(ALICE, "2026-12-16T10:15", "2026-12-17T10:15")                                  # a quarter of an hour left for others
        self.book(BOB, "2026-12-17T10:15", "2026-12-18T10:15")                                    # someone else, right after
        self.assertEqual(len(self.stored()), 3)

    def test_a_cancelled_booking_no_longer_counts(self):
        first = self.book(ALICE, "2026-12-15T10:00", "2026-12-16T10:00")
        bookings.cancel(self.store, ALICE, self.rid, first["id"], now=NOW)
        self.book(ALICE, "2026-12-16T10:00", "2026-12-17T10:00")
        self.assertEqual(len(self.stored()), 2)

    def test_a_block_is_not_part_of_anyones_run_and_has_no_run_of_its_own(self):
        self.book(ROOT, "2026-12-15T10:00", "2026-12-20T10:00", note="service", block=True)
        self.book(ROOT, "2026-12-20T10:00", "2026-12-25T10:00", note="service", block=True)     # blocks run on without limit
        self.book(ALICE, "2026-12-25T10:00", "2026-12-26T10:00")
        self.assertEqual(len(self.stored()), 3)

    def test_the_run_follows_the_limit_of_the_type(self):
        self.rules(max_hours=2)
        self.book(ALICE, "2026-12-15T10:00", "2026-12-15T11:00")
        self.book(ALICE, "2026-12-15T11:00", "2026-12-15T12:00")
        e = self.refused(ValidationError, self.book, ALICE, "2026-12-15T12:00", "2026-12-15T12:15")
        self.assertIn("2 hours", e.errors["end"])

    def test_a_bookable_setting_without_keys_means_the_defaults(self):
        self.store.save_schema("kit", dict(KIT, bookable={}), ROOT)
        self.book(ALICE, "2026-12-14T10:00", "2026-12-15T10:00")                              # 24 hours
        self.refused(ValidationError, self.book, ALICE, "2026-12-17T10:00", "2026-12-18T10:15")      # 24 hours and 15 minutes


class TimeStep(Booking):
    def test_the_quarters_of_an_hour_are_fine(self):
        for start, end in (("10:00", "10:15"), ("10:15", "10:30"), ("10:30", "10:45"), ("10:45", "11:00")):
            self.book(ALICE, f"2026-12-15T{start}", f"2026-12-15T{end}")
        self.assertEqual(len(self.stored()), 4)

    def test_other_minutes_and_seconds_are_refused(self):
        for start, end, field in (("2026-12-15T10:10", "2026-12-15T11:00", "start"), ("2026-12-15T10:00", "2026-12-15T11:05", "end"),
                                  ("2026-12-15T10:00:30", "2026-12-15T11:00", "start"), ("2026-12-15T10:00", "2026-12-15T11:00:01", "end")):
            self.assertIn(field, self.refused(ValidationError, self.book, ALICE, start, end).errors, (start, end))
        self.assertFalse(self.file().exists())

    def test_the_end_must_come_after_the_start(self):
        for end in ("2026-12-15T10:00", "2026-12-15T09:45", "2026-12-14T10:00"):
            self.assertIn("end", self.refused(ValidationError, self.book, ALICE, "2026-12-15T10:00", end).errors, end)


class Length(Booking):
    def test_the_default_is_24_hours_and_a_booking_may_cross_midnight(self):
        self.book(ALICE, "2026-12-15T20:00", "2026-12-16T20:00")
        e = self.refused(ValidationError, self.book, ALICE, "2026-12-20T20:00", "2026-12-21T20:15")
        self.assertIn("end", e.errors)
        self.assertIn("24 hours", e.errors["end"])

    def test_the_type_sets_the_longest_booking_and_it_can_take_days(self):
        self.rules(max_hours=2)
        self.book(ALICE, "2026-12-15T10:00", "2026-12-15T12:00")
        self.assertIn("end", self.refused(ValidationError, self.book, ALICE, "2026-12-16T10:00", "2026-12-16T12:15").errors)
        self.rules(max_hours=72)
        self.book(ALICE, "2026-12-17T08:00", "2026-12-20T08:00")                                # a long run over several days
        self.assertIn("end", self.refused(ValidationError, self.book, ALICE, "2026-12-21T08:00", "2026-12-24T08:15").errors)

    def test_nothing_is_longer_than_14_days_whatever_the_setting_says(self):
        path = pathlib.Path(self.repo, "config", "types", "kit.yaml")                         # a hand-edited file can say anything
        path.write_text(json.dumps(dict(KIT, bookable=dict(RULES, max_hours=5000))), encoding="utf-8")
        self.store.reload()
        self.assertEqual(perms.bookable_setting(self.store.schemas["kit"])["max_hours"], 336)
        self.book(ALICE, "2026-12-15T00:00", "2026-12-29T00:00")
        self.assertIn("end", self.refused(ValidationError, self.book, ALICE, "2027-01-01T00:00", "2027-01-15T00:15").errors)


class HowFarAhead(Booking):
    def test_the_default_is_30_days_counted_in_days_not_hours(self):
        self.book(ALICE, "2027-01-13T23:45", "2027-01-14T00:15")                                 # starts on the 30th day from Monday 14 December
        e = self.refused(ValidationError, self.book, ALICE, "2027-01-14T00:00", "2027-01-14T01:00")
        self.assertIn("start", e.errors)

    def test_the_type_sets_how_far_ahead(self):
        self.rules(days_ahead=2)
        self.book(ALICE, "2026-12-16T10:00", "2026-12-16T11:00")
        self.assertIn("start", self.refused(ValidationError, self.book, ALICE, "2026-12-17T10:00", "2026-12-17T11:00").errors)
        self.rules(days_ahead=90)
        self.book(ALICE, "2027-03-10T10:00", "2027-03-10T11:00")


class Past(Booking):
    def test_a_booking_cannot_start_before_the_current_step(self):
        self.book(ALICE, "2026-12-14T09:00", "2026-12-14T09:30")                                  # it is 09:07: the step 09:00 has begun, and counts
        e = self.refused(ValidationError, self.book, ALICE, "2026-12-14T08:45", "2026-12-14T09:00")
        self.assertIn("start", e.errors)

    def test_on_the_dot_the_step_before_is_over(self):
        now = at("2026-12-14T09:15")
        self.refused(ValidationError, self.book, ALICE, "2026-12-14T09:00", "2026-12-14T09:30", now=now)
        self.book(ALICE, "2026-12-14T09:15", "2026-12-14T09:30", now=now)

    def test_yesterday_and_last_year_are_refused(self):
        for start in ("2026-12-13T10:00", "2025-12-15T10:00"):
            self.assertIn("start", self.refused(ValidationError, self.book, ALICE, start, "2026-12-15T10:00").errors, start)


class Overlap(Booking):
    def setUp(self):
        super().setUp()
        self.first = self.book(ALICE, "2026-12-15T10:00", "2026-12-15T11:00")

    def test_every_kind_of_overlap_is_refused_and_nothing_is_written(self):
        for start, end in (("2026-12-15T10:00", "2026-12-15T11:00"), ("2026-12-15T10:30", "2026-12-15T11:30"), ("2026-12-15T09:30", "2026-12-15T10:15"),
                           ("2026-12-15T10:15", "2026-12-15T10:45"), ("2026-12-15T09:00", "2026-12-15T12:00"), ("2026-12-15T08:00", "2026-12-16T08:00")):
            before = self.commits()
            self.refused(Conflict, self.book, BOB, start, end)
            self.assertEqual((self.commits(), self.stored()), (before, [self.first]), (start, end))

    def test_back_to_back_is_fine_on_both_sides(self):
        self.book(BOB, "2026-12-15T11:00", "2026-12-15T12:00")
        self.book(BOB, "2026-12-15T09:00", "2026-12-15T10:00")
        self.assertEqual(len(self.stored()), 3)

    def test_the_refusal_says_who_has_the_time(self):
        e = self.refused(Conflict, self.book, BOB, "2026-12-15T10:30", "2026-12-15T11:30")
        self.assertIn("Alice A", str(e))
        self.assertIn("10:00", str(e))

    def test_a_cancelled_booking_no_longer_blocks(self):
        bookings.cancel(self.store, ALICE, self.rid, self.first["id"], now=NOW)
        self.book(BOB, "2026-12-15T10:00", "2026-12-15T11:00")

    def test_a_booking_that_started_in_the_month_before_still_blocks(self):
        self.book(ALICE, "2026-12-31T22:00", "2027-01-01T02:00")
        self.refused(Conflict, self.book, BOB, "2027-01-01T00:30", "2027-01-01T01:00")
        self.book(BOB, "2027-01-01T02:00", "2027-01-01T03:00")

    def test_the_same_time_on_another_item_is_free(self):
        other = self.store.create("kit", ALICE, "Kit two", {})
        self.book(BOB, "2026-12-15T10:00", "2026-12-15T11:00", rid=other)

    def test_two_people_at_once_get_one_booking(self):
        """Two server processes, the same repository: the check and the write happen inside the same lock."""
        users = {"alice": ALICE, "bob": BOB, "root": ROOT}
        stores = [Store(self.repo, users_lookup=users.get) for _ in range(6)]
        wait, outcome = threading.Barrier(len(stores)), []

        def go(store, who):
            wait.wait()
            try:
                self.book(who, "2026-12-16T10:00", "2026-12-16T11:00", store=store)
                outcome.append("booked")
            except Conflict:
                outcome.append("taken")
        threads = [threading.Thread(target=go, args=(s, (ALICE, BOB)[i % 2])) for i, s in enumerate(stores)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(sorted(outcome), ["booked"] + ["taken"] * (len(stores) - 1))
        self.assertEqual(len([b for b in self.stored() if b["start"] == "2026-12-16T10:00"]), 1)


class Who(Booking):
    def test_everyone_who_sees_the_item_may_book_by_default(self):
        self.book(BOB, "2026-12-15T10:00", "2026-12-15T11:00")

    def test_with_who_admin_only_administrators_book(self):
        self.rules(who="admin")
        self.refused(Forbidden, self.book, BOB, "2026-12-15T10:00", "2026-12-15T11:00")
        self.refused(Forbidden, self.book, ALICE, "2026-12-15T10:00", "2026-12-15T11:00")          # not even the one who made the record
        self.assertFalse(self.file().exists())
        self.book(ROOT, "2026-12-15T10:00", "2026-12-15T11:00")

    def test_an_item_nobody_may_see_does_not_exist_for_them(self):
        self.store.save_schema("vault", dict(KIT, name="Vault", prefix="VT", permissions={"read": "admin"}), ROOT, create=True)
        vault = self.store.create("vault", ROOT, "Vault one", {})
        for call in (lambda: self.book(BOB, "2026-12-15T10:00", "2026-12-15T11:00", rid=vault),
                     lambda: bookings.list_bookings(self.store, BOB, vault, "2026-12-01T00:00", "2027-01-01T00:00")):
            self.refused(NotFound, call)
        self.book(ROOT, "2026-12-15T10:00", "2026-12-15T11:00", rid=vault)

    def test_an_unknown_id_does_not_exist(self):
        self.refused(NotFound, self.book, ALICE, "2026-12-15T10:00", "2026-12-15T11:00", rid="KT-99")

    def test_only_lab_records_can_be_booked(self):
        self.store.save_schema("kit", dict(KIT, permissions={"personal": "all"}), ROOT)
        mine = self.store.create("kit", ALICE, "My kit", {}, personal=True)
        self.refused(NotFound, self.book, ALICE, "2026-12-15T10:00", "2026-12-15T11:00", rid=mine)
        self.assertFalse(perms.is_bookable(self.store.records[mine], self.store.schemas["kit"]))
        self.assertTrue(perms.is_bookable(self.store.records[self.rid], self.store.schemas["kit"]))


class Archived(Booking):
    def setUp(self):
        super().setUp()
        self.earlier = self.book(BOB, "2026-12-15T10:00", "2026-12-15T11:00")
        self.store.set_archived(self.rid, ALICE, True)

    def test_an_archived_item_takes_no_new_bookings_not_even_from_those_who_still_see_it(self):
        for who in (ALICE, ROOT):
            e = self.refused(ValidationError, self.book, who, "2026-12-16T10:00", "2026-12-16T11:00")
            self.assertIn("archived", str(e))
        self.refused(ValidationError, self.book, ROOT, "2026-12-16T10:00", "2026-12-16T11:00", block=True)
        self.assertEqual(self.stored(), [self.earlier])

    def test_its_bookings_are_hidden_from_people_who_cannot_see_it(self):
        self.refused(NotFound, bookings.list_bookings, self.store, BOB, self.rid, "2026-12-01T00:00", "2027-01-01T00:00")
        self.refused(NotFound, bookings.cancel, self.store, BOB, self.rid, self.earlier["id"], now=NOW)
        self.assertEqual(bookings.my_bookings(self.store, BOB, now=NOW), [])
        for who in (ALICE, ROOT):
            self.assertEqual(len(bookings.list_bookings(self.store, who, self.rid, "2026-12-01T00:00", "2027-01-01T00:00")), 1)

    def test_restoring_the_item_brings_its_bookings_back(self):
        self.store.set_archived(self.rid, ALICE, False)
        self.assertEqual(len(bookings.list_bookings(self.store, BOB, self.rid, "2026-12-01T00:00", "2027-01-01T00:00")), 1)
        self.book(BOB, "2026-12-16T10:00", "2026-12-16T11:00")


class Cancel(Booking):
    def setUp(self):
        super().setUp()
        self.mine = self.book(ALICE, "2026-12-15T10:00", "2026-12-15T11:00")

    def cancel(self, who, booking=None, now=NOW):
        return bookings.cancel(self.store, who, self.rid, (booking or self.mine)["id"], now=now)

    def test_the_person_who_booked_cancels_and_the_booking_stays_in_the_file_marked(self):
        before = self.commits()
        done = self.cancel(ALICE, now=at("2026-12-14T12:30"))
        self.assertEqual(self.commits(), before + 1)
        self.assertEqual(self.head_message(), f"{self.rid}: cancel booking by alice")
        self.assertEqual((done["cancelled_at"], done["cancelled_by"]), ("2026-12-14T12:30:00", "alice"))
        self.assertEqual(self.stored(), [done])
        self.assertEqual({k: v for k, v in done.items() if not k.startswith("cancelled")}, {k: v for k, v in self.mine.items() if not k.startswith("cancelled")})
        self.assertEqual(bookings.list_bookings(self.store, ALICE, self.rid, "2026-12-01T00:00", "2027-01-01T00:00"), [])
        shown = bookings.list_bookings(self.store, ALICE, self.rid, "2026-12-01T00:00", "2027-01-01T00:00", include_cancelled=True)
        self.assertEqual(shown, [done])

    def test_an_administrator_cancels_anyones_booking(self):
        done = self.cancel(ROOT)
        self.assertEqual(done["cancelled_by"], "root")
        self.assertEqual(self.head_message(), f"{self.rid}: cancel booking by root")

    def test_someone_else_cannot(self):
        self.refused(Forbidden, self.cancel, BOB)
        self.assertIsNone(self.stored()[0]["cancelled_at"])

    def test_a_booking_that_is_running_can_be_cancelled_one_that_has_ended_cannot(self):
        self.cancel(ALICE, now=at("2026-12-15T10:30"))
        other = self.book(ALICE, "2026-12-16T10:00", "2026-12-16T11:00")
        self.refused(Conflict, self.cancel, ALICE, other, now=at("2026-12-16T11:00"))
        self.refused(Conflict, self.cancel, ROOT, other, now=at("2026-12-17T08:00"))
        self.cancel(ALICE, other, now=at("2026-12-16T10:59"))

    def test_a_booking_cannot_be_cancelled_twice(self):
        self.cancel(ALICE)
        before = self.commits()
        self.refused(Conflict, self.cancel, ALICE)
        self.assertEqual(self.commits(), before)

    def test_an_unknown_booking_does_not_exist(self):
        self.refused(NotFound, bookings.cancel, self.store, ALICE, self.rid, "deadbeef", now=NOW)
        self.refused(NotFound, bookings.cancel, self.store, ALICE, "KT-99", self.mine["id"], now=NOW)

    def test_the_rule_for_a_person_is_in_perms(self):
        self.assertTrue(perms.can_cancel(ALICE, self.mine))
        self.assertTrue(perms.can_cancel(ROOT, self.mine))
        self.assertFalse(perms.can_cancel(BOB, self.mine))
        self.assertFalse(perms.can_cancel(dict(ALICE, active=False), self.mine))
        self.assertFalse(perms.can_cancel(None, self.mine))
        self.assertTrue(bookings.cancellable(ALICE, self.mine, NOW))
        self.assertFalse(bookings.cancellable(ALICE, self.mine, at("2026-12-15T11:00")))
        self.assertFalse(bookings.cancellable(BOB, self.mine, NOW))


class Change(Booking):
    """A person changes their own booking: its times and its note, until it has ended (the same rules as a new booking)."""
    def setUp(self):
        super().setUp()
        self.mine = self.book(ALICE, "2026-12-15T10:00", "2026-12-15T11:00", note="first")

    def change(self, who, booking, start=None, end=None, note=None, now=NOW, rid=None):
        return bookings.change(self.store, who, rid or self.rid, booking["id"], start or booking["start"], end or booking["end"],
                               note=booking["note"] if note is None else note, now=now)

    def test_the_times_and_the_note_change_in_place_and_it_is_one_commit_by_the_person(self):
        before = self.commits()
        b = self.change(ALICE, self.mine, "2026-12-15T14:00", "2026-12-15T16:30", "second")
        self.assertEqual(self.commits(), before + 1)
        self.assertEqual(self.head_message(), f"{self.rid}: change booking by alice")
        self.assertEqual(self.store.git("log", "-1", "--format=%an").strip(), "alice")
        self.assertEqual(self.store.git("status", "--porcelain").strip(), "")
        self.assertEqual(self.stored(), [b])
        self.assertEqual({k: b[k] for k in b if k not in ("start", "end", "note")}, {k: self.mine[k] for k in self.mine if k not in ("start", "end", "note")})
        self.assertEqual((b["start"], b["end"], b["note"]), ("2026-12-15T14:00", "2026-12-15T16:30", "second"))

    def test_nothing_changed_is_no_commit(self):
        before = self.commits()
        self.assertEqual(self.change(ALICE, self.mine), self.mine)
        self.assertEqual(self.commits(), before)

    def test_only_the_person_or_an_administrator_changes_it_and_it_stays_the_persons(self):
        self.refused(Forbidden, self.change, BOB, self.mine, note="mine now")
        b = self.change(ROOT, self.mine, "2026-12-15T12:00", "2026-12-15T13:00")
        self.assertEqual((b["by"], self.stored()[0]["by"]), ("alice", "alice"))
        self.assertEqual(self.store.git("log", "-1", "--format=%an").strip(), "root")

    def test_a_cancelled_booking_and_one_that_has_ended_stay_as_they_are(self):
        done = self.book(ALICE, "2026-12-16T10:00", "2026-12-16T11:00")
        bookings.cancel(self.store, ALICE, self.rid, done["id"], now=NOW)
        self.refused(Conflict, self.change, ALICE, done, "2026-12-16T12:00", "2026-12-16T13:00")
        self.refused(Conflict, self.change, ALICE, self.mine, note="late", now=at("2026-12-15T11:00"))
        self.assertEqual([b["note"] for b in self.stored()], ["first", ""])                              # nothing was written

    def test_a_booking_moves_to_the_file_of_the_month_it_now_starts_in(self):
        b = self.book(ALICE, "2026-12-30T10:00", "2026-12-30T11:00")
        moved = self.change(ALICE, b, "2027-01-02T10:00", "2027-01-02T11:00")
        self.assertEqual(self.stored("2027-01"), [moved])
        self.assertEqual([x["id"] for x in self.stored("2026-12")], [self.mine["id"]])
        self.assertEqual(self.store.git("status", "--porcelain").strip(), "")

    def test_its_own_old_time_does_not_stand_in_its_way_but_other_bookings_do(self):
        self.book(BOB, "2026-12-15T12:00", "2026-12-15T13:00")
        self.change(ALICE, self.mine, "2026-12-15T10:30", "2026-12-15T11:30")                    # overlaps its old self
        e = self.refused(Conflict, self.change, ALICE, self.mine, end="2026-12-15T12:30")
        self.assertIn("Bob", str(e))
        self.assertEqual(self.stored()[0]["end"], "2026-12-15T11:30")                                      # the refused one changed nothing

    def test_the_rules_of_a_new_booking_hold(self):
        for start, end, field in (("2026-12-15T10:10", "2026-12-15T11:00", "start"), ("2026-12-15T10:00", "2026-12-15T09:00", "end"),
                                  ("2026-12-13T10:00", "2026-12-13T11:00", "start"), ("2026-12-15T10:00", "2026-12-16T10:15", "end"),
                                  ("2027-02-15T10:00", "2027-02-15T11:00", "start")):
            before = self.commits()
            self.assertIn(field, self.refused(ValidationError, self.change, ALICE, self.mine, start, end).errors, (start, end))
            self.assertEqual(self.commits(), before)
        self.assertIn("note", self.refused(ValidationError, self.change, ALICE, self.mine, note="x" * 201).errors)

    def test_a_change_counts_with_the_bookings_that_touch_it_but_not_with_its_old_self(self):
        long = self.book(ALICE, "2026-12-20T00:00", "2026-12-20T20:00")                           # 20 hours
        near = self.book(ALICE, "2026-12-20T21:00", "2026-12-20T22:00")
        self.change(ALICE, near, "2026-12-20T20:00", "2026-12-20T22:00")                          # joins them: 22 hours
        e = self.refused(ValidationError, self.change, ALICE, near, "2026-12-20T20:00", "2026-12-21T00:15")
        self.assertIn("end", e.errors)
        self.change(ALICE, long, "2026-12-20T00:00", "2026-12-20T20:00", note="own old time is not counted twice")

    def test_a_booking_under_way_keeps_its_start_and_may_change_its_end_and_note(self):
        began = self.book(ALICE, "2026-12-14T08:00", "2026-12-14T11:00", now=at("2026-12-14T07:00"))
        self.assertIn("start", self.refused(ValidationError, self.change, ALICE, began, "2026-12-14T08:15", "2026-12-14T11:00").errors)
        self.assertIn("end", self.refused(ValidationError, self.change, ALICE, began, end="2026-12-14T09:00").errors)             # the past
        done_early = self.change(ALICE, began, end="2026-12-14T09:15", note="done early")
        self.assertEqual((done_early["start"], done_early["end"]), ("2026-12-14T08:00", "2026-12-14T09:15"))
        self.change(ALICE, done_early, end="2026-12-14T12:00")

    def test_a_record_that_is_archived_takes_no_change(self):
        self.store.set_archived(self.rid, ALICE, True)
        self.refused(ValidationError, self.change, ALICE, self.mine, note="x")

    def test_a_block_changes_by_administrators_only_and_keeps_its_freedom_of_length(self):
        block = self.book(ROOT, "2026-12-22T08:00", "2026-12-22T12:00", note="service", block=True)
        self.refused(Forbidden, self.change, ALICE, block, note="mine")
        b = self.change(ROOT, block, "2026-12-22T08:00", "2027-01-30T08:00")
        self.assertEqual(b["end"], "2027-01-30T08:00")
        self.assertTrue(self.stored("2026-12")[-1]["block"])

    def test_find_gives_the_booking_to_those_who_see_the_record(self):
        self.assertEqual(bookings.find(self.store, BOB, self.rid, self.mine["id"]), self.mine)
        self.refused(NotFound, bookings.find, self.store, BOB, self.rid, "deadbeef")
        self.refused(NotFound, bookings.find, self.store, BOB, "KT-99", self.mine["id"])

    def test_changeable_follows_the_rules_of_cancelling_and_of_booking(self):
        rec, schema = self.store.records[self.rid], self.store.schemas["kit"]
        block = self.book(ROOT, "2026-12-22T08:00", "2026-12-22T12:00", note="service", block=True)
        can = lambda who, b, now=NOW: bookings.changeable(who, rec, schema, b, now)
        self.assertEqual([can(ALICE, self.mine), can(BOB, self.mine), can(ROOT, self.mine)], [True, False, True])
        self.assertEqual([can(ALICE, block), can(ROOT, block)], [False, True])
        self.assertFalse(can(ALICE, self.mine, at("2026-12-15T11:00")))                          # it has ended
        self.assertFalse(can(ALICE, dict(self.mine, cancelled_at="2026-12-14T09:00:00")))
        admin_only = dict(schema, bookable=dict(schema["bookable"], who="admin"))
        self.assertFalse(bookings.changeable(ALICE, rec, admin_only, self.mine, NOW))            # the type no longer takes bookings from her
        self.assertTrue(bookings.changeable(ROOT, rec, admin_only, self.mine, NOW))

    def test_what_a_person_does_not_see_cannot_be_changed(self):
        self.refused(NotFound, self.change, ALICE, self.mine, note="x", rid="KT-99")
        self.refused(NotFound, bookings.change, self.store, ALICE, self.rid, "deadbeef", "2026-12-15T10:00", "2026-12-15T11:00", now=NOW)

    def test_read_only_maintenance_stops_everyone_but_administrators(self):
        self.store.read_only = lambda: {"message": "upgrade"}
        self.refused(ReadOnly, self.change, ALICE, self.mine, note="x")


class MyCalendar(Booking):
    """A person's own bookings over every record they see, for a time range: what the calendar of My bookings shows."""
    def setUp(self):
        super().setUp()
        self.other = self.store.create("kit", ALICE, "Kit two", {})
        self.past = self.book(ALICE, "2026-12-09T10:00", "2026-12-09T11:00", note="past", now=at("2026-12-01T09:00"))
        self.one = self.book(ALICE, "2026-12-15T10:00", "2026-12-15T11:00", note="one")
        self.two = self.book(ALICE, "2026-12-15T10:30", "2026-12-15T12:00", note="two", rid=self.other)
        self.late = self.book(ALICE, "2026-12-30T10:00", "2026-12-30T11:00", note="late")
        self.book(BOB, "2026-12-16T10:00", "2026-12-16T11:00", note="not hers")
        self.book(ROOT, "2026-12-17T10:00", "2026-12-17T11:00", note="block", block=True)
        self.gone = self.book(ALICE, "2026-12-18T10:00", "2026-12-18T11:00", note="gone")
        bookings.cancel(self.store, ALICE, self.rid, self.gone["id"], now=NOW)

    def calendar(self, who, start, end):
        found, ranked = bookings.my_calendar(self.store, who, start, end)
        return [(rec["id"], b["note"]) for rec, b in found], ranked

    def test_it_lists_only_her_bookings_in_the_range_past_ones_too_in_order_of_time(self):
        found, _ = self.calendar(ALICE, "2026-12-07T00:00", "2026-12-14T00:00")
        self.assertEqual(found, [(self.rid, "past")])
        found, _ = self.calendar(ALICE, "2026-12-14T00:00", "2026-12-21T00:00")
        self.assertEqual(found, [(self.rid, "one"), (self.other, "two")])                     # not Bob's, not the block, not the cancelled one

    def test_a_booking_that_only_touches_the_range_is_not_in_it_and_one_that_runs_into_it_is(self):
        self.assertEqual(self.calendar(ALICE, "2026-12-15T11:00", "2026-12-15T12:00")[0], [(self.other, "two")])
        self.assertEqual(self.calendar(ALICE, "2026-12-15T12:00", "2026-12-15T13:00")[0], [])

    def test_the_ranked_records_are_all_those_she_has_a_booking_on_whatever_the_range(self):
        _, ranked = self.calendar(ALICE, "2026-12-14T00:00", "2026-12-21T00:00")
        self.assertEqual(ranked, sorted([self.rid, self.other]))
        self.assertEqual(self.calendar(BOB, "2026-12-14T00:00", "2026-12-21T00:00"), ([(self.rid, "not hers")], [self.rid]))
        self.assertEqual(self.calendar(ROOT, "2026-12-14T00:00", "2026-12-21T00:00"), ([], []))        # a block is not the administrator's booking

    def test_nothing_of_a_record_she_can_no_longer_see(self):
        self.store.set_archived(self.other, ALICE, True)
        self.assertEqual(self.calendar(BOB, "2026-12-14T00:00", "2026-12-21T00:00")[1], [self.rid])
        self.store.set_archived(self.rid, ALICE, True)
        self.assertEqual(self.calendar(BOB, "2026-12-14T00:00", "2026-12-21T00:00"), ([], []))

    def test_a_bad_range_is_refused(self):
        self.refused(ValidationError, bookings.my_calendar, self.store, ALICE, "soon", "2026-12-21T00:00")


class Choosable(Booking):
    """The items a person may book, for the list to choose from on My bookings."""
    def ids(self, who):
        return [rec["id"] for rec in bookings.bookable_records(self.store, who)]

    def test_every_item_of_a_bookable_type_that_the_person_sees_in_order_of_id(self):
        second = self.store.create("kit", ALICE, "Kit two", {})
        self.assertEqual(self.ids(BOB), [self.rid, second])

    def test_not_an_archived_item_a_personal_one_or_one_of_a_type_without_the_setting(self):
        self.store.save_schema("kit", dict(KIT, permissions={"personal": "all"}), ROOT)
        self.store.create("kit", ALICE, "My kit", {}, personal=True)
        archived = self.store.create("kit", ALICE, "Put away", {})
        self.store.set_archived(archived, ALICE, True)
        self.assertEqual(self.ids(ALICE), [self.rid])
        self.assertEqual(self.ids(BOB), [self.rid])                                 # the archived one is hidden from him as well
        self.assertTrue(self.a)                                                      # a strain exists, and is not in the list

    def test_not_an_item_the_person_may_not_see(self):
        self.store.save_schema("vault", dict(KIT, name="Vault", prefix="VT", permissions={"read": "admin"}), ROOT, create=True)
        vault = self.store.create("vault", ROOT, "Vault one", {})
        self.assertEqual(self.ids(BOB), [self.rid])
        self.assertEqual(self.ids(ROOT), [self.rid, vault])

    def test_not_an_item_whose_type_lets_only_administrators_book(self):
        self.rules(who="admin")
        self.assertEqual(self.ids(ALICE), [])
        self.assertEqual(self.ids(ROOT), [self.rid])


class Blocks(Booking):
    def test_an_administrator_blocks_a_time_with_a_note(self):
        b = self.book(ROOT, "2026-12-17T13:00", "2026-12-17T17:00", note="maintenance", block=True)
        self.assertTrue(b["block"])
        self.refused(Conflict, self.book, ALICE, "2026-12-17T16:00", "2026-12-17T18:00")
        self.assertEqual(self.head_message(), f"{self.rid}: book by root")

    def test_other_people_cannot_block(self):
        self.refused(Forbidden, self.book, ALICE, "2026-12-17T13:00", "2026-12-17T17:00", block=True)
        self.assertFalse(self.file().exists())

    def test_blocks_ignore_the_longest_booking_and_how_far_ahead(self):
        self.rules(max_hours=2, days_ahead=3)
        self.book(ROOT, "2026-12-30T08:00", "2027-02-20T08:00", note="service", block=True)                      # weeks, far ahead
        self.assertEqual(len(self.stored()), 1)

    def test_blocks_keep_the_step_and_the_past_and_the_overlap_rules(self):
        self.assertIn("start", self.refused(ValidationError, self.book, ROOT, "2026-12-17T13:10", "2026-12-17T14:00", block=True).errors)
        self.assertIn("start", self.refused(ValidationError, self.book, ROOT, "2026-12-13T13:00", "2026-12-17T14:00", block=True).errors)
        self.book(BOB, "2026-12-17T13:00", "2026-12-17T14:00")
        self.refused(Conflict, self.book, ROOT, "2026-12-17T12:00", "2026-12-17T13:15", block=True)

    def test_a_long_block_that_began_months_ago_still_blocks(self):
        self.book(ROOT, "2026-12-15T08:00", "2027-03-15T08:00", note="move", block=True)
        later = at("2027-02-10T09:00")
        self.refused(Conflict, self.book, BOB, "2027-02-11T10:00", "2027-02-11T11:00", now=later)
        found = bookings.list_bookings(self.store, BOB, self.rid, "2027-02-11T00:00", "2027-02-12T00:00")
        self.assertEqual([b["note"] for b in found], ["move"])

    def test_only_administrators_cancel_a_block(self):
        b = self.book(ROOT, "2026-12-17T13:00", "2026-12-17T17:00", block=True)
        self.refused(Forbidden, bookings.cancel, self.store, ALICE, self.rid, b["id"], now=NOW)
        bookings.cancel(self.store, ROOT, self.rid, b["id"], now=NOW)

    def test_a_block_is_not_a_booking_of_the_administrator_in_my_bookings(self):
        self.book(ROOT, "2026-12-17T13:00", "2026-12-17T17:00", block=True)
        self.assertEqual(bookings.my_bookings(self.store, ROOT, now=NOW), [])


class Reading(Booking):
    def test_everyone_who_sees_the_item_sees_who_booked_it(self):
        self.book(ALICE, "2026-12-15T10:00", "2026-12-15T11:00")
        self.assertEqual([b["by"] for b in bookings.list_bookings(self.store, BOB, self.rid, "2026-12-15T00:00", "2026-12-16T00:00")], ["alice"])

    def test_only_what_touches_the_range_is_listed_and_a_booking_from_before_counts(self):
        self.book(ALICE, "2026-12-14T22:00", "2026-12-15T02:00")
        self.book(ALICE, "2026-12-16T10:00", "2026-12-16T11:00")
        self.book(ALICE, "2026-12-18T10:00", "2026-12-18T11:00")
        found = bookings.list_bookings(self.store, BOB, self.rid, "2026-12-15T00:00", "2026-12-17T00:00")
        self.assertEqual([b["start"] for b in found], ["2026-12-14T22:00", "2026-12-16T10:00"])
        self.assertEqual(bookings.list_bookings(self.store, BOB, self.rid, "2026-12-15T02:00", "2026-12-16T10:00"), [])         # edges touch, no overlap

    def test_a_file_changed_by_hand_is_read_again_every_time(self):
        self.book(ALICE, "2026-12-15T10:00", "2026-12-15T11:00")
        path = self.file()
        items = json.loads(path.read_text(encoding="utf-8"))
        items[0]["note"] = "edited"
        path.write_text(json.dumps(items), encoding="utf-8")
        self.assertEqual(bookings.list_bookings(self.store, BOB, self.rid, "2026-12-15T00:00", "2026-12-16T00:00")[0]["note"], "edited")

    def test_a_broken_file_is_reported_not_ignored(self):
        self.book(ALICE, "2026-12-15T10:00", "2026-12-15T11:00")
        self.file().write_text("[{", encoding="utf-8")
        self.refused(StoreError, bookings.list_bookings, self.store, BOB, self.rid, "2026-12-15T00:00", "2026-12-16T00:00")

    def test_my_bookings_are_mine_current_and_in_order(self):
        running = self.book(ALICE, "2026-12-14T09:00", "2026-12-14T09:30")                   # it is 09:07: running now
        later = self.book(ALICE, "2027-01-05T10:00", "2027-01-05T11:00")
        soon = self.book(ALICE, "2026-12-15T10:00", "2026-12-15T11:00")
        self.book(BOB, "2026-12-16T10:00", "2026-12-16T11:00")                                 # not hers
        cancelled = self.book(ALICE, "2026-12-17T10:00", "2026-12-17T11:00")
        bookings.cancel(self.store, ALICE, self.rid, cancelled["id"], now=NOW)
        other = self.store.create("kit", BOB, "Kit two", {})
        elsewhere = self.book(ALICE, "2026-12-14T15:00", "2026-12-14T16:00", rid=other)       # another item: listed too, in the order of time
        pairs = lambda now: [(rec["id"], b["id"]) for rec, b in bookings.my_bookings(self.store, ALICE, now=now)]
        self.assertEqual(pairs(NOW), [(self.rid, running["id"]), (other, elsewhere["id"]), (self.rid, soon["id"]), (self.rid, later["id"])])
        self.assertEqual(pairs(at("2026-12-14T09:30"))[0], (other, elsewhere["id"]))          # the one that ended is gone

    def test_read_only_maintenance_stops_everyone_but_administrators(self):
        mine = self.book(ALICE, "2026-12-15T10:00", "2026-12-15T11:00")
        self.store.read_only = lambda: {"message": "upgrade"}
        self.refused(ReadOnly, self.book, ALICE, "2026-12-16T10:00", "2026-12-16T11:00")
        self.refused(ReadOnly, bookings.cancel, self.store, ALICE, self.rid, mine["id"], now=NOW)
        self.assertEqual(len(bookings.list_bookings(self.store, ALICE, self.rid, "2026-12-01T00:00", "2027-01-01T00:00")), 1)       # reading is fine
        self.book(ROOT, "2026-12-16T10:00", "2026-12-16T11:00")


class LabTime(unittest.TestCase):
    def test_now_follows_the_lab_time_zone(self):
        with mock.patch.dict(os.environ, {"SHELFBLAZER_TZ": "Pacific/Kiritimati"}):
            east = bookings.lab_now()
        with mock.patch.dict(os.environ, {"SHELFBLAZER_TZ": "Pacific/Pago_Pago"}):
            west = bookings.lab_now()
        self.assertGreaterEqual((east - west) - dt.timedelta(hours=25), -dt.timedelta(seconds=10))
        self.assertIsNone(east.tzinfo)                                                      # the lab's wall-clock time, as in the files
        self.assertEqual(east.microsecond, 0)

    def test_without_the_setting_it_is_the_servers_time(self):
        env = {k: v for k, v in os.environ.items() if k != "SHELFBLAZER_TZ"}
        with mock.patch.dict(os.environ, env, clear=True):
            self.assertIsNone(bookings.lab_timezone())
            self.assertLess(abs(bookings.lab_now() - dt.datetime.now()), dt.timedelta(seconds=5))

    def test_a_name_that_is_no_time_zone_is_refused_with_a_sentence(self):
        for bad in ("Nowhere/Land", "../etc/passwd", "Europe/"):
            with mock.patch.dict(os.environ, {"SHELFBLAZER_TZ": bad}):
                with self.assertRaises(StoreError) as cm:
                    bookings.lab_timezone()
                self.assertIn("SHELFBLAZER_TZ", str(cm.exception))

    def test_the_current_step(self):
        self.assertEqual(bookings.current_step(at("2026-12-14T09:07:42")), at("2026-12-14T09:00"))
        self.assertEqual(bookings.current_step(at("2026-12-14T09:15:00")), at("2026-12-14T09:15"))
        self.assertEqual(bookings.current_step(at("2026-12-14T23:59:59")), at("2026-12-14T23:45"))


class Setting(unittest.TestCase):
    def test_a_type_without_the_setting_is_not_bookable(self):
        self.assertIsNone(perms.bookable_setting({}))
        self.assertIsNone(perms.bookable_setting({"bookable": None}))
        self.assertIsNone(perms.bookable_setting({"bookable": "yes"}))

    def test_missing_keys_take_the_defaults_and_bad_values_too(self):
        self.assertEqual(perms.bookable_setting({"bookable": {}}), {"max_hours": 24, "days_ahead": 30, "who": "all"})
        self.assertEqual(perms.bookable_setting({"bookable": {"max_hours": 6, "days_ahead": 7, "who": "admin"}}), {"max_hours": 6, "days_ahead": 7, "who": "admin"})
        self.assertEqual(perms.bookable_setting({"bookable": {"max_hours": "x", "days_ahead": -3, "who": "nobody"}}), {"max_hours": 24, "days_ahead": 30, "who": "all"})
        self.assertEqual(perms.bookable_setting({"bookable": {"max_hours": 9999}})["max_hours"], 336)

    def test_who_may_book(self):
        rec, open_ = {"id": "KT-1", "type": "kit", "archived": False}, {"bookable": {}}
        shut = {"bookable": {"who": "admin"}}
        self.assertTrue(perms.can_book(ALICE, rec, open_))
        self.assertFalse(perms.can_book(ALICE, rec, shut))
        self.assertTrue(perms.can_book(ROOT, rec, shut))
        self.assertFalse(perms.can_book(None, rec, open_))
        self.assertFalse(perms.can_book(dict(ALICE, active=False), rec, open_))
        self.assertFalse(perms.can_book(ALICE, dict(rec, archived=True), open_))
        self.assertFalse(perms.can_book(ALICE, dict(rec, id="KT-P1~alice"), open_))
        self.assertFalse(perms.can_book(ALICE, rec, {}))
        self.assertFalse(perms.can_book(ALICE, rec, {"bookable": {}, "permissions": {"read": "admin"}}))
        self.assertTrue(perms.can_block(ROOT, rec, shut))
        self.assertFalse(perms.can_block(ALICE, rec, open_))
        self.assertFalse(perms.can_block(ROOT, dict(rec, archived=True), open_))

    def test_the_types_page_checks_the_setting(self):
        def problems(bookable):
            return schema_edit.validate_schema("kit", dict(KIT, bookable=bookable), {})
        self.assertEqual(problems({}), [])
        self.assertEqual(problems({"max_hours": 336, "days_ahead": 365, "who": "admin"}), [])
        for bad in ("yes", True, [], {"max_hours": 0}, {"max_hours": 337}, {"max_hours": 2.5}, {"max_hours": "5"}, {"max_hours": True}, {"days_ahead": 0},
                    {"days_ahead": 366}, {"who": "everyone"}, {"who": None}, {"hours": 5}):
            self.assertTrue(any("bookable" in p or "booking" in p for p in problems(bad)), bad)

    def test_changing_the_setting_from_the_types_page(self):
        s = schema_edit.update_settings(KIT, bookable={"max_hours": "6", "days_ahead": "14", "who": "admin"})
        self.assertEqual(s["bookable"], {"max_hours": 6, "days_ahead": 14, "who": "admin"})
        self.assertEqual(schema_edit.update_settings(s, name="Kit")["bookable"], s["bookable"])                          # left alone when not given
        self.assertNotIn("bookable", schema_edit.update_settings(s, bookable=False))
        self.assertEqual(schema_edit.update_settings(KIT, bookable={})["bookable"], {"max_hours": 24, "days_ahead": 30, "who": "all"})
        for bad in ({"max_hours": "many"}, {"max_hours": "0"}, {"max_hours": "400"}, {"days_ahead": "-1"}, {"days_ahead": ""}, {"who": "all and sundry"}):
            with self.assertRaises(schema_edit.SchemaError, msg=bad):
                schema_edit.update_settings(KIT, bookable=dict({"max_hours": "5", "days_ahead": "5", "who": "all"}, **bad))
        self.assertEqual(KIT["bookable"], RULES)                                                                         # the argument is not changed


class FileSetting(Booking):
    def test_a_bad_setting_in_a_file_is_a_warning_and_the_defaults_apply(self):
        path = pathlib.Path(self.repo, "config", "types", "kit.yaml")
        path.write_text(json.dumps(dict(KIT, bookable={"max_hours": 0, "who": "all"})), encoding="utf-8")
        self.store.reload()
        self.assertTrue(any("kit" in w and "bookable" in w for w in self.store.schema_warnings), self.store.schema_warnings)
        self.assertEqual(perms.bookable_setting(self.store.schemas["kit"])["max_hours"], 24)


class Maintenance(Booking):
    """A rename of the ID prefix takes the bookings along; a booked record does not leave for a personal collection."""
    def setUp(self):
        super().setUp()
        self.first = self.book(BOB, "2026-12-15T10:00", "2026-12-15T11:00", note="calibration")

    def test_the_preview_counts_the_booking_folders_and_changes_nothing(self):
        before = self.store.git("rev-parse", "HEAD")
        report = self.store.rename_prefix("kit", "KX", dry_run=True)
        self.assertEqual(report["bookings"], 1)
        self.assertEqual(self.store.git("rev-parse", "HEAD"), before)
        self.assertTrue(self.file().exists())

    def test_the_bookings_move_with_the_record_in_the_same_commit(self):
        before = self.commits()
        self.store.rename_prefix("kit", "KX")
        self.assertEqual(self.commits(), before + 1)
        self.assertFalse(os.path.exists(os.path.join(self.repo, "bookings", "KT-1")))
        self.assertTrue(self.file(rid="KX-1").exists())
        self.assertEqual(self.store.git("status", "--porcelain").strip(), "")
        fresh = Store(self.repo, users_lookup={"alice": ALICE, "bob": BOB, "root": ROOT}.get)
        self.assertEqual([b["id"] for b in bookings.list_bookings(fresh, ALICE, "KX-1", "2026-12-01T00:00", "2027-01-01T00:00")], [self.first["id"]])
        self.assertIn("bookings/KX-1/2026-12.json", self.store.git("show", "--name-only", "--format=", "HEAD"))
        self.book(ALICE, "2026-12-15T12:00", "2026-12-15T13:00", rid="KX-1")                       # and the new ID takes new bookings
        self.refused(Conflict, self.book, ALICE, "2026-12-15T10:30", "2026-12-15T11:30", rid="KX-1")
        self.assertEqual(self.store.resolve("KT-1"), "KX-1")                                       # the old ID still names the record

    def test_only_the_folders_of_the_renamed_type_move(self):
        self.store.save_schema("strain", dict(STRAIN, bookable={}), ROOT)
        self.book(ALICE, "2026-12-15T10:00", "2026-12-15T11:00", rid=self.a[0])
        self.store.rename_prefix("kit", "KX")
        self.assertEqual(sorted(os.listdir(os.path.join(self.repo, "bookings"))), ["KX-1", self.a[0]])

    def test_a_record_without_bookings_renames_as_before(self):
        other = self.store.create("kit", ALICE, "Kit two", {})
        self.store.rename_prefix("kit", "KX")
        self.assertEqual(self.store.resolve(other), other.replace("KT", "KX"))
        self.assertEqual(sorted(os.listdir(os.path.join(self.repo, "bookings"))), ["KX-1"])

    def test_a_change_in_the_bookings_folder_that_is_not_committed_stops_a_rename(self):
        path = self.file()
        path.write_text(path.read_text(encoding="utf-8").replace("calibration", "changed by hand"), encoding="utf-8")
        e = self.refused(StoreError, self.store.rename_prefix, "kit", "KX")
        self.assertIn("uncommitted", str(e))
        self.assertTrue(self.file().exists())

    def test_a_booked_record_does_not_go_to_a_personal_collection(self):
        self.store.save_schema("kit", dict(KIT, permissions={"personal": "all"}), ROOT)
        plan = personal.plan_to_personal(self.store, ALICE, [self.rid])                        # Alice made KT-1, and it has bookings
        self.assertEqual(plan["moving"], [])                                                   # it stays: the plan says why
        self.assertEqual([text for _, text in plan["problems"]], ["has bookings, which cannot move to a personal collection"])
        self.assertTrue(bookings.has_bookings(self.store, self.rid))
        free = self.store.create("kit", ALICE, "Kit two", {})
        self.assertFalse(bookings.has_bookings(self.store, free))
        self.assertEqual(personal.plan_to_personal(self.store, ALICE, [free])["problems"], [])


class Guards(unittest.TestCase):
    def test_nothing_in_the_booking_code_names_a_kind_of_item(self):
        """The rule is for any type: the words of one lab's things do not belong in the code (docs and examples may use them)."""
        root = pathlib.Path(__file__).resolve().parents[2]
        for rel in ("packages/shelfblazer/bookings.py",):
            text = (root / rel).read_text(encoding="utf-8").lower()
            for word in ("instrument", "microscope", "confocal"):
                self.assertNotIn(word, text, rel)


if __name__ == "__main__":
    unittest.main()
