"""The booking script (static/bookings.js) run with the events a browser sends, in JavaScriptCore with a small stand-in for the page
(fakedom.js). It is what no page test can show: that a drag over several free quarters ends in the small window, and that the window
then stays open. Skipped where the engine is missing (it ships with macOS)."""
import json, os, pathlib, subprocess, tempfile, unittest

HERE = pathlib.Path(__file__).resolve().parent
SCRIPT = HERE.parent / "shelfblazer_app" / "static" / "bookings.js"
JSC = "/System/Library/Frameworks/JavaScriptCore.framework/Versions/A/Helpers/jsc"


def run(setup, steps):
    """Build the page with ``setup`` (a JS expression for the options of page()), load the script, then run ``steps`` (JS that ends by
    printing one JSON object with print(JSON.stringify(...))). Returns that object."""
    source = "\n".join([(HERE / "fakedom.js").read_text(encoding="utf-8"), f"var p = page({setup});", SCRIPT.read_text(encoding="utf-8"), steps])
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as fh:
        fh.write(source)
    try:
        out = subprocess.run([JSC, fh.name], capture_output=True, text=True, timeout=30)
    finally:
        os.unlink(fh.name)
    if out.returncode:
        raise AssertionError(out.stdout + out.stderr)
    return json.loads(out.stdout.strip().splitlines()[-1])


# the events of a drag as a browser sends them: press on the first quarter, move over the others, let go; the click that follows goes to the
# nearest element that holds both the place where the button went down and the place where it came up (here the table body), or to the
# quarter itself when they are the same
def drag(first, last, middle=()):
    over = "".join(f'fire(p.cells["{t}"], "mouseover");' for t in (*middle, last))
    click = f'fire(p.cells["{first}"], "click");' if first == last else 'fire(p.tbody, "click");'
    return f'fire(p.cells["{first}"], "mousedown");{over}fire(p.cells["{last}"], "mouseup");{click}'


def state(extra=""):
    return ('print(JSON.stringify({open: !p.pop.hidden, fresh: p.fresh ? !p.fresh.hidden : null, change: !p.change.hidden, cancel: !p.cancel.hidden,'
            ' start: p.fresh ? field(p.fresh, "start") : "", end: p.fresh ? field(p.fresh, "end") : "",'
            ' picked: Object.keys(p.cells).filter(function (t) { return p.cells[t].classList.contains("pick"); })' + extra + '}));')


@unittest.skipUnless(os.path.exists(JSC), "JavaScriptCore is not here")
class Window(unittest.TestCase):
    def test_one_click_on_a_free_quarter_opens_the_window_for_an_hour(self):
        s = run("{fresh: true, item: true}", drag("09:00", "09:00") + state())
        self.assertEqual((s["open"], s["fresh"], s["change"], s["start"], s["end"]), (True, True, False, "2026-12-15T09:00", "2026-12-15T10:00"))
        self.assertEqual(s["picked"], [])

    def test_a_drag_over_several_quarters_opens_the_window_and_it_stays_open(self):
        s = run("{fresh: true, item: true}", drag("09:00", "09:45", middle=("09:15", "09:30")) + state())
        self.assertEqual((s["open"], s["fresh"], s["start"], s["end"]), (True, True, "2026-12-15T09:00", "2026-12-15T10:00"))
        self.assertEqual(s["picked"], [])

    def test_a_drag_upwards_gives_the_same_time(self):
        s = run("{fresh: true, item: true}", drag("09:30", "09:00", middle=("09:15",)) + state())
        self.assertEqual((s["open"], s["start"], s["end"]), (True, "2026-12-15T09:00", "2026-12-15T09:45"))

    def test_while_dragging_the_quarters_in_between_are_marked(self):
        s = run("{fresh: true, item: true}", 'fire(p.cells["09:00"], "mousedown"); fire(p.cells["09:15"], "mouseover"); fire(p.cells["09:30"], "mouseover");' + state())
        self.assertEqual((s["open"], s["picked"]), (False, ["09:00", "09:15", "09:30"]))

    def test_the_same_on_the_page_of_an_item_where_the_window_has_no_item_list(self):
        s = run("{fresh: true, form: true}", drag("09:00", "09:30", middle=("09:15",)) + state())
        self.assertEqual((s["open"], s["fresh"], s["start"], s["end"]), (True, True, "2026-12-15T09:00", "2026-12-15T09:45"))

    def test_escape_closes_it_and_so_does_a_click_somewhere_else_later(self):
        s = run("{fresh: true, item: true}", drag("09:00", "09:30", middle=("09:15",)) + 'fire(document, "keydown", {key: "Escape"});' + state())
        self.assertFalse(s["open"])
        later = 'var real = Date.now; Date.now = function () { return real() + 5000; }; fire(body, "click");'
        s = run("{fresh: true, item: true}", drag("09:00", "09:30", middle=("09:15",)) + later + state())
        self.assertFalse(s["open"])

    def test_without_the_window_a_drag_fills_the_form_under_the_calendar(self):
        s = run("{form: true}", drag("09:00", "09:30", middle=("09:15",)) + 'print(JSON.stringify({start: field(p.form, "start"), end: field(p.form, "end")}));')
        self.assertEqual(s, {"start": "2026-12-15T09:00", "end": "2026-12-15T09:45"})

    def test_a_click_on_an_entry_opens_the_window_for_changing_it(self):
        s = run("{fresh: true, item: true}", 'fire(p.entry, "click");' + state(', action: p.change.action, cancel_action: p.cancel.action, from: field(p.change, "start")'))
        self.assertEqual((s["open"], s["change"], s["cancel"], s["fresh"]), (True, True, True, False))
        self.assertEqual((s["action"], s["cancel_action"], s["from"]), ("/r/KT-1/book/abc", "/r/KT-1/book/abc/cancel", "2026-12-15T11:00"))


def warning():
    return ('print(JSON.stringify({shown: !p.warn.hidden, text: p.warn.textContent || "", disabled: !!p.book.disabled, asked: fetches.map(function (f) { return f.url; })}));')


@unittest.skipUnless(os.path.exists(JSC), "JavaScriptCore is not here")
class Overlap(unittest.TestCase):
    """The window asks what is in the way once it has an item, a start and an end, says so in red, and does not let the booking be sent."""
    def test_with_an_item_chosen_the_window_asks_and_a_booking_in_the_way_is_said_and_stops_the_button(self):
        s = run("{fresh: true, item: true}", drag("09:00", "09:00") + 'p.picker.value = "KT-1"; fire(p.picker, "change");'
                'reply(0, "KT-1 Kit one is already booked by Kim: Tue 15 Dec 09:00 to 10:00.");' + warning())
        self.assertEqual(s["asked"], ["/me/bookings/check?item=KT-1&start=2026-12-15T09%3A00&end=2026-12-15T10%3A00"])
        self.assertEqual((s["shown"], s["disabled"]), (True, True))
        self.assertIn("already booked by Kim", s["text"])

    def test_nothing_is_asked_before_there_is_an_item(self):
        s = run("{fresh: true, item: true}", drag("09:00", "09:00") + warning())
        self.assertEqual((s["asked"], s["shown"], s["disabled"]), ([], False, False))

    def test_nothing_in_the_way_leaves_the_note_hidden_and_the_button_free(self):
        s = run("{fresh: true, item: true}", drag("09:00", "09:00") + 'p.picker.value = "KT-1"; fire(p.picker, "change"); reply(0, "");' + warning())
        self.assertEqual((s["shown"], s["disabled"], s["text"]), (False, False, ""))

    def test_a_form_that_is_sent_while_something_is_in_the_way_is_stopped(self):
        s = run("{fresh: true, item: true}", drag("09:00", "09:00") + 'p.picker.value = "KT-1"; fire(p.picker, "change"); reply(0, "taken");'
                'var ev = fire(p.fresh, "submit"); print(JSON.stringify({stopped: ev.defaultPrevented}));')
        self.assertTrue(s["stopped"])
        s = run("{fresh: true, item: true}", drag("09:00", "09:00") + 'p.picker.value = "KT-1"; fire(p.picker, "change"); reply(0, "");'
                'var ev = fire(p.fresh, "submit"); print(JSON.stringify({stopped: ev.defaultPrevented}));')
        self.assertFalse(s["stopped"])

    def test_changing_the_item_or_the_times_asks_again_and_the_note_goes_when_it_is_free(self):
        s = run("{fresh: true, item: true}", drag("09:00", "09:00") + 'p.picker.value = "KT-1"; fire(p.picker, "change"); reply(0, "taken");'
                'p.picker.value = "KT-2"; fire(p.picker, "change"); reply(1, "");'
                'p.fresh.querySelector("input[name=end]").value = "2026-12-15T11:00"; fire(p.fresh.querySelector("input[name=end]"), "input"); reply(2, "taken again");' + warning())
        self.assertEqual(len(s["asked"]), 3)
        self.assertTrue(s["asked"][1].startswith("/me/bookings/check?item=KT-2"))
        self.assertTrue(s["asked"][2].endswith("&end=2026-12-15T11%3A00"))
        self.assertEqual((s["shown"], s["disabled"], s["text"]), (True, True, "taken again"))

    def test_an_answer_that_comes_late_for_an_earlier_question_is_ignored(self):
        s = run("{fresh: true, item: true}", drag("09:00", "09:00") + 'p.picker.value = "KT-1"; fire(p.picker, "change");'
                'p.picker.value = "KT-2"; fire(p.picker, "change"); reply(1, ""); reply(0, "taken by the old question");' + warning())
        self.assertEqual((s["shown"], s["disabled"]), (False, False))

    def test_an_end_that_is_not_after_the_start_asks_nothing_and_clears_the_note(self):
        s = run("{fresh: true, item: true}", drag("09:00", "09:00") + 'p.picker.value = "KT-1"; fire(p.picker, "change"); reply(0, "taken");'
                'p.fresh.querySelector("input[name=end]").value = "2026-12-15T08:00"; fire(p.fresh.querySelector("input[name=end]"), "change");' + warning())
        self.assertEqual((len(s["asked"]), s["shown"], s["disabled"]), (1, False, False))

    def test_a_question_that_fails_says_nothing_and_does_not_block(self):
        s = run("{fresh: true, item: true}", drag("09:00", "09:00") + 'p.picker.value = "KT-1"; fire(p.picker, "change"); fetches[0].later.reject("offline");' + warning())
        self.assertEqual((s["shown"], s["disabled"]), (False, False))

    def test_on_the_page_of_an_item_it_asks_at_once_for_that_item(self):
        s = run('{fresh: true, form: true, dataItem: "KT-7"}', drag("09:00", "09:30", middle=("09:15",)) + 'reply(0, "KT-7 is already booked");' + warning())
        self.assertEqual(s["asked"], ["/me/bookings/check?item=KT-7&start=2026-12-15T09%3A00&end=2026-12-15T09%3A45"])
        self.assertEqual((s["shown"], s["disabled"]), (True, True))

    def test_the_next_time_the_window_opens_it_starts_clean(self):
        s = run("{fresh: true, item: true}", drag("09:00", "09:00") + 'p.picker.value = "KT-1"; fire(p.picker, "change"); reply(0, "taken");'
                'fire(document, "keydown", {key: "Escape"});' + drag("09:30", "09:30") + warning())
        self.assertEqual((s["shown"], s["disabled"]), (False, False))


# a drag over two days, as the page shows only 09:00 to 10:45 of each: what lies between (11:00 to 08:45) is not on the page
MANY = "{fresh: true, item: true, days: 2, shown: [9, 11]}"


def across(first, first_day, last, last_day, middle=""):
    a = "p.cells" if first_day == 15 else "p.cells2"
    b = "p.cells" if last_day == 15 else "p.cells2"
    return f'fire({a}["{first}"], "mousedown");{middle}fire({b}["{last}"], "mouseover");fire({b}["{last}"], "mouseup");fire(p.tbody, "click");'


@unittest.skipUnless(os.path.exists(JSC), "JavaScriptCore is not here")
class ManyDays(unittest.TestCase):
    def test_a_drag_into_the_next_day_picks_from_the_first_quarter_to_the_last_across_the_hours_that_are_not_shown(self):
        s = run(MANY, across("10:30", 15, "09:30", 16) + state())
        self.assertEqual((s["open"], s["start"], s["end"]), (True, "2026-12-15T10:30", "2026-12-16T09:45"))

    def test_the_quarters_on_both_days_are_marked_while_dragging(self):
        s = run(MANY, 'fire(p.cells["10:30"], "mousedown"); fire(p.cells2["09:15"], "mouseover");'
                'print(JSON.stringify({one: Object.keys(p.cells).filter(function (t) { return p.cells[t].classList.contains("pick"); }),'
                ' two: Object.keys(p.cells2).filter(function (t) { return p.cells2[t].classList.contains("pick"); })}));')
        self.assertEqual(s, {"one": ["10:30", "10:45"], "two": ["09:00", "09:15"]})

    def test_a_drag_backwards_into_the_day_before_is_the_same_time(self):
        s = run(MANY, across("09:30", 16, "10:30", 15) + state())
        self.assertEqual((s["open"], s["start"], s["end"]), (True, "2026-12-15T10:30", "2026-12-16T09:45"))

    def test_a_booking_in_the_way_stops_the_pick_before_it(self):
        s = run("{fresh: true, item: true, days: 2, shown: [9, 11], booked2: [\"09:00\"]}", across("10:30", 15, "09:30", 16) + state())
        self.assertEqual((s["open"], s["start"], s["end"]), (True, "2026-12-15T10:30", "2026-12-15T11:00"))

    def test_the_drag_stays_a_single_click_for_one_hour_and_inside_a_day_as_before(self):
        s = run(MANY, drag("09:00", "09:00") + state())
        self.assertEqual((s["start"], s["end"]), ("2026-12-15T09:00", "2026-12-15T10:00"))
        s = run(MANY, drag("09:00", "09:30", middle=("09:15",)) + state())
        self.assertEqual((s["start"], s["end"]), ("2026-12-15T09:00", "2026-12-15T09:45"))

    def test_the_form_under_the_calendar_gets_both_days(self):
        s = run("{form: true, days: 2, shown: [9, 11]}", across("10:30", 15, "09:15", 16) + 'print(JSON.stringify({start: field(p.form, "start"), end: field(p.form, "end")}));')
        self.assertEqual(s, {"start": "2026-12-15T10:30", "end": "2026-12-16T09:30"})

    def test_the_question_about_what_is_in_the_way_gets_the_two_days(self):
        s = run(MANY, across("10:30", 15, "09:30", 16) + 'p.picker.value = "KT-1"; fire(p.picker, "change");' + warning())
        self.assertEqual(s["asked"], ["/me/bookings/check?item=KT-1&start=2026-12-15T10%3A30&end=2026-12-16T09%3A45"])


if __name__ == "__main__":
    unittest.main()
