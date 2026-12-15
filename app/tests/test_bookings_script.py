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


if __name__ == "__main__":
    unittest.main()
