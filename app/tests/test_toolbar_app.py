"""The slim toolbar of the lists and of the home search (design D50): what is used on every visit is on the page (search, owner, + New),
the rest sits in the ⋯ menu or shows up only when it matters (close spellings, archived records, sequence search)."""
import re, unittest

from test_app import Base, read, tags

DNA = "ATGGTTTACTCCTATACCGAGAAAAAACGTTAGCC"


def toolbar(page):
    """The search form of a list or of the home page."""
    start = page.index("data-live")
    return page[page.rindex("<form", 0, start):page.index("</form>", start)]


def menu(page):
    """The ⋯ menu of a list."""
    start = page.index('<details class="more">')
    return page[start:page.index("</details>", start)]


def results(page):
    return page[page.index('id="results"'):]


class Toolbar(Base):
    def setUp(self):
        super().setUp()
        for n in ("alpha", "beta"):
            self.create("alice", name=n)
        self.c = self.client("alice")

    def test_a_list_shows_search_and_owner_only(self):
        form = toolbar(self.c.get("/t/strain").text)
        self.assertEqual(len(tags(form, "input", type="search")), 1)
        self.assertEqual([s["name"] for s in tags(form, "select")], ["owner"])
        self.assertEqual(tags(form, "input", type="checkbox"), [])
        self.assertNotIn("Table</a>", form)
        self.assertTrue(tags(form, "select", name="owner", aria_label="Owner"))     # no visible label: the first choice says it
        self.assertTrue(tags(form, "option", value="", _text="All owners"))
        self.assertNotIn("<label", form)

    def test_the_menu_sits_right_of_the_owner_filter(self):
        page = self.c.get("/t/strain").text
        form = toolbar(page)
        self.assertLess(form.index("</select>"), form.index('<details class="more">'))
        self.assertLess(form.index('<details class="more">'), form.index("applybtn"))
        self.assertNotIn("<details", page[page.index('class="hero"'):page.index("data-live")].split("<form")[0])
        self.assertIn('<div class="ownerfilter"><select name="owner"', form)
        css = read("style.css")                                  # on a phone only the owner filter moves to a line of its own, on the
        self.assertIn(".tools .flt,.tools .textswitch,.tools .ownerfilter{order:1}", css)            # right: the menu stays by the search
        self.assertIn(".tools .ownerfilter{flex-basis:100%;justify-content:flex-end}", css)
        self.assertNotIn(".tools:has(select[name=owner])", css)

    def test_the_home_search_is_the_box_alone(self):
        for url in ("/", "/?q=alpha"):
            form = toolbar(self.c.get(url).text)
            self.assertEqual(len(tags(form, "input", type="search")), 1, url)
            self.assertEqual(tags(form, "input", type="checkbox"), [], url)

    def test_the_menu_holds_select_import_and_the_view(self):
        page = self.c.get("/t/strain").text
        m = menu(page)
        self.assertTrue(tags(m, "summary", aria_label="More actions"))
        self.assertTrue(tags(m, "button", id="bulk-toggle", _text="Select to edit or export"))
        self.assertTrue(tags(m, "a", href="/t/strain/import", _text="Import from a file…"))
        self.assertTrue(tags(m, "a", id="viewswitch", _text="Show as cards"))
        self.assertIn("+ New strain", page[:page.index('<details class="more">')])          # the main action stays outside
        cards = menu(self.c.get("/t/strain?view=cards").text)
        self.assertTrue(tags(cards, "a", id="viewswitch", _text="Show as table"))
        self.assertNotIn("bulk-toggle", cards)

    def test_the_view_link_follows_the_live_search(self):
        link = tags(self.c.get("/t/strain?q=alpha").text, "a", id="viewswitch")[0]
        self.assertIn("q=alpha", link["href"])
        self.assertIn("data-follow", link)
        self.assertIn("a[data-follow]", read("live.js"))

    def test_the_menu_closes_on_escape_and_outside_clicks(self):
        js = read("app.js")
        self.assertIn("details.more[open]", js)

    def test_the_selection_bar_is_short(self):
        page = self.c.get("/t/strain").text
        bar = page[page.index('<form id="bulk"'):]
        bar = bar[:bar.index("</form>")]
        self.assertEqual([b.get("id") for b in tags(bar, "button")], ["bulk-go", "bulk-export", "bulk-done"])
        self.assertTrue(tags(bar, "button", id="bulk-done", aria_label="Done selecting"))
        self.assertNotIn("bulk-clear", read("bulk.js"))


class KeyHelpBesideOwner(unittest.TestCase):
    """In a narrow window the line of key help shares the owner filter's row: the help on the left, wrapping as needed, the filter on the
    right. Where the filter is up beside the search box (wide windows), the help keeps its own line above the results."""

    def test_the_script_moves_the_help_into_that_row(self):
        js, css = read("results.js"), read("style.css")
        for needle in ('matchMedia("(max-width: 640px)")', 'form.querySelector(".ownerfilter")', "pick.insertBefore(hint, pick.firstChild)",
                       "box.parentNode.insertBefore(hint, box)"):
            self.assertIn(needle, js)
        self.assertIn(".ownerfilter .keyhint{flex:1 1 0;min-width:0;margin:0 8px 0 0}", css)
        self.assertIn(".ownerfilter{display:flex;align-items:flex-start;min-width:0}", css)     # help over several lines: the filter stays at the top


class CloseSpellings(Base):
    def setUp(self):
        super().setUp()
        self.create("alice", name="Ampicillin stock")
        self.c = self.client("alice")

    def test_a_line_says_that_close_spellings_were_added(self):
        for url in ("/t/strain?q=Ampicilin", "/?q=Ampicilin"):
            part = results(self.c.get(url).text)
            self.assertIn("Includes close spellings", part, url)
            self.assertTrue(tags(part, "a", _text="Exact only"), url)
        for url in ("/t/strain?q=Ampicillin", "/?q=Ampicillin", "/t/strain"):
            self.assertNotIn("close spellings", results(self.c.get(url).text), url)       # nothing was added: nothing to say

    def test_exact_only_is_kept_and_can_be_undone(self):
        for url in ("/t/strain?q=Ampicilin&fuzzy=0", "/?q=Ampicilin&fuzzy=0"):
            page = self.c.get(url).text
            self.assertNotIn("Ampicillin stock", page, url)
            self.assertTrue(tags(toolbar(page), "input", type="hidden", name="fuzzy", value="0"), url)   # typing on keeps it
            self.assertTrue(tags(results(page), "a", _text="Include close spellings"), url)
        self.assertFalse(tags(toolbar(self.c.get("/t/strain").text), "input", name="fuzzy"))


class ArchivedLine(Base):
    def setUp(self):
        super().setUp()
        self.create("alice", name="kept one")
        self.gone = self.create("alice", name="kept two")
        self.post(self.client("alice"), f"/r/{self.gone}/archive")
        self.c = self.client("alice")

    def test_it_says_how_many_are_left_out_and_shows_them(self):
        for url, text in (("/t/strain", "1 archived not shown"), ("/t/strain?q=kept", "1 archived match not shown"),
                          ("/?q=kept", "1 archived match not shown"), ("/?q=two", "1 archived match not shown")):
            part = results(self.c.get(url).text)
            self.assertIn(text, part, url)
            link = tags(part, "a", _text="Show")
            self.assertTrue(link and "archived=1" in link[0]["href"], url)

    def test_shown_archived_records_can_be_hidden_again(self):
        for url in ("/t/strain?archived=1", "/?q=kept&archived=1"):
            page = self.c.get(url).text
            self.assertIn(f'data-href="/r/{self.gone}"', page, url)
            self.assertTrue(tags(toolbar(page), "input", type="hidden", name="archived", value="1"), url)
            hide = tags(results(page), "a", _text="Hide")
            self.assertTrue(hide and "archived=1" not in hide[0]["href"], url)

    def test_no_line_when_there_is_nothing_to_show(self):
        for url in ("/t/plasmid", "/?q=one"):
            self.assertNotIn("not shown", self.c.get(url).text, url)
        bob = self.client("bob")                                                           # he may not see her archived record
        for url in ("/t/strain", "/t/strain?q=kept", "/?q=two"):
            self.assertNotIn("not shown", bob.get(url).text, url)


class HomeResults(Base):
    def setUp(self):
        super().setUp()
        self.create("alice", name="zebra strain")
        self.c = self.client("alice")

    def test_no_column_headings_and_the_type_name_opens_its_list(self):
        page = self.c.get("/?q=zebra").text
        self.assertNotIn("<thead", results(page))
        self.assertTrue(tags(page, "a", class_="typechip", href="/t/strain?q=zebra"))
        self.assertNotIn("open list", page)

    def test_the_total_shows_only_with_several_types(self):
        self.assertNotRegex(self.c.get("/?q=zebra").text, r"\d+ results?<")
        self.create("alice", "plasmid", name="zebra plasmid")
        self.assertIn("2 results<", self.c.get("/?q=zebra").text)

    def test_the_heading_is_for_screen_readers_only_so_the_box_never_moves(self):
        for url in ("/", "/?q=zebra"):
            page = self.c.get(url).text
            self.assertTrue(tags(page, "h1", class_="sr", _text="Search"), url)
        self.assertIn("1 record<", results(self.c.get("/").text))                           # the counts left the heading for the results area


class SequenceOffer(Base):
    def setUp(self):
        super().setUp()
        self.store.save_schema("oligo", {"name": "Oligo", "prefix": "OL", "list_columns": ["id", "name"], "sequence_search": "sequence", "fields": [
            {"key": "name", "label": "Name", "type": "text", "required": True},
            {"key": "sequence", "label": "Sequence", "type": "text", "validate": "dna"}]}, self.users.get("root"), create=True)
        self.store.create("oligo", self.users.get("alice"), "gene", {"sequence": DNA})
        self.c = self.client("alice")

    def test_it_is_offered_when_the_text_looks_like_dna(self):
        part = results(self.c.get("/t/oligo", params={"q": "tcctatacc gag"}).text)
        link = tags(part, "a", _text="Search sequences instead")
        self.assertTrue(link and "seq=1" in link[0]["href"])
        for q in ("tcctatacc", "gene", "hello world today"):                               # too short, or not bases
            self.assertNotIn("Search sequences instead", self.c.get("/t/oligo", params={"q": q}).text, q)
        self.assertNotIn("Search sequences instead", self.c.get("/t/strain", params={"q": "tcctataccgag"}).text)   # type without the setting

    def test_the_menu_starts_a_sequence_search_and_the_toolbar_ends_it(self):
        page = self.c.get("/t/oligo").text
        self.assertNotIn('name="mm"', page)
        self.assertTrue(tags(menu(page), "a", _text="Search by sequence"))
        on = self.c.get("/t/oligo", params={"q": "tcctatacc", "seq": "1"}).text
        form = toolbar(on)
        self.assertTrue(tags(form, "input", type="hidden", name="seq", value="1"))
        self.assertTrue(tags(form, "input", type="number", name="mm"))
        back = tags(form, "a", _text="Search text instead")
        self.assertTrue(back and "seq=1" not in back[0]["href"])
        self.assertNotIn("Search by sequence", menu(on))


if __name__ == "__main__":
    unittest.main()
