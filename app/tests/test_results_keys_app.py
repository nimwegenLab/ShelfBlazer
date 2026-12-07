"""Search results: the menu's order, copy buttons, the copy format on the account page and the script that adds the keys (design 6, "Keys and
copying"). What the keys do in the browser is checked by hand; here: what the pages hand to the script."""
import html, re, unittest

from test_app import PW, Base, STRAIN, leaked_keys, read, tags


def sections(page):
    """[(type slug, collection)] of the tables of a Home search, in page order, from the links on their headings."""
    return [(m.group(1), m.group(2) or "lab") for m in re.finditer(r'class="typechip" href="/t/(\w+)\?q=[^"&]*(?:&(?:amp;)?archived=1)?(?:&(?:amp;)?c=(\w+))?"', page)]


class Order(Base):
    def setUp(self):
        super().setUp()
        root = self.users.get("root")
        for slug in ("strain", "plasmid"):
            self.store.save_schema(slug, dict(self.store.schemas[slug], permissions={"personal": "all"}), root)
        self.alice, self.bob = self.users.get("alice"), self.users.get("bob")
        self.create("bob", name="zebra lab strain")
        self.create("bob", "plasmid", name="zebra lab plasmid")
        self.store.create("plasmid", self.alice, "zebra my plasmid", {}, personal=True)
        self.store.create("strain", self.alice, "zebra my strain", {}, personal=True)
        self.store.create("strain", self.bob, "zebra bobs strain", {}, personal=True)
        self.a = self.client("alice")

    def found(self):
        return sections(self.a.get("/?q=zebra").text)

    def test_results_follow_the_menu_order_lab_first_then_mine_then_other_peoples(self):
        bob = self.users.get("bob")["uid"]
        self.assertEqual(self.found(), [("strain", "lab"), ("plasmid", "lab"), ("strain", "mine"), ("plasmid", "mine"), ("strain", bob)])

    def test_moving_a_type_in_the_menu_moves_its_results(self):
        bob = self.users.get("bob")["uid"]
        self.store.move_type("plasmid", "up", self.users.get("root"))
        self.assertEqual(self.found(), [("plasmid", "lab"), ("strain", "lab"), ("plasmid", "mine"), ("strain", "mine"), ("strain", bob)])


class Buttons(Base):
    def setUp(self):
        super().setUp()
        self.store.save_schema("strain", dict(STRAIN, permissions={"personal": "all"}), self.users.get("root"))
        self.alice, self.bob = self.users.get("alice"), self.users.get("bob")
        self.lab = self.create("alice", name="MG1655 lacZ::gfp")
        self.mine = self.store.create("strain", self.alice, "MG1655 mine", {}, personal=True)
        self.bobs = self.store.create("strain", self.bob, "MG1655 bobs", {}, personal=True)
        self.a, self.b = self.client("alice"), self.client("bob")

    def button(self, page, rid):
        found = [t for t in tags(page, "button", class_="copybtn") if t.get("data-copy-id") == rid]
        self.assertEqual(len(found), 1, rid)
        return found[0]

    def test_every_result_has_a_copy_button_with_the_text_ready(self):
        page = self.a.get("/?q=MG1655").text
        b = self.button(page, self.lab)
        self.assertEqual(b["data-copy-text"], f"[{self.lab}]({{origin}}/r/{self.lab}) MG1655 lacZ::gfp")
        self.assertEqual(b["data-copy-html"], f'<a href="{{origin}}/r/{self.lab}">{self.lab}</a> MG1655 lacZ::gfp')
        self.assertEqual(b["data-copy-label"], self.lab)
        self.assertIn("Copy link", b["title"])
        self.assertIn(self.lab, b["aria-label"])

    def test_personal_ids_are_copied_as_people_see_them_and_linked_by_key(self):
        page = self.a.get("/?q=MG1655").text
        mine = self.button(page, self.mine)
        self.assertEqual(mine["data-copy-label"], "ST-P1")
        self.assertEqual(mine["data-copy-text"], f"[ST-P1]({{origin}}/r/{self.mine}) MG1655 mine")
        other = self.button(page, self.bobs)
        self.assertRegex(other["data-copy-label"], r"^ST-P1\[\w+\]$")
        self.assertRegex(other["data-copy-text"], r"^\[ST-P1\\\[\w+\\\]\]\(\{origin\}/r/ST-P1~\w+\) MG1655 bobs$")
        self.assertEqual(leaked_keys(page), [])

    def test_a_name_with_quotes_and_tags_cannot_break_out_of_the_attribute(self):
        rid = self.create("alice", name='zq"b <i>c</i> *d*')
        page = self.a.get("/?q=zq").text
        self.assertNotIn("<i>c</i>", page)
        b = self.button(page, rid)
        self.assertEqual(b["data-copy-text"], f"[{rid}]({{origin}}/r/{rid}) zq\"b \\<i\\>c\\</i\\> \\*d\\*")

    def test_the_lists_have_the_buttons_too(self):
        page = self.a.get("/t/strain").text
        self.assertTrue(self.button(page, self.lab))
        self.assertEqual(len(tags(page, "th", class_="copycell")), 1)
        self.assertTrue(self.button(self.a.get("/t/strain?c=mine").text, self.mine))

    def test_the_record_page_has_a_copy_button_also_for_people_who_cannot_edit_it(self):
        for who in (self.a, self.b):
            page = who.get(f"/r/{self.lab}").text
            btn = [t for t in tags(page, "button", class_="copybtn")]
            self.assertEqual(len(btn), 1)
            self.assertEqual(btn[0]["data-copy-id"], self.lab)
            self.assertIn("Copy link", btn[0]["_text"])

    def test_show_all_can_be_reached_with_the_keys(self):
        for i in range(11):
            self.create("alice", name=f"zebra {i}")
        page = self.a.get("/?q=zebra").text
        self.assertEqual(len(tags(page, "a", data_nav="")), 1)
        self.assertEqual(len(re.findall(r'<tr data-href=', page)), 10)

    def test_the_pages_load_the_script_and_the_live_search_tells_when_it_is_busy(self):
        for url in ("/", "/t/strain", f"/r/{self.lab}"):
            self.assertIn('src="/static/results.js"', self.a.get(url).text, url)
        self.assertEqual(self.a.get("/static/results.js").status_code, 200)
        self.assertIn("sbLiveBusy", read("live.js"))


class Format(Base):
    def setUp(self):
        super().setUp()
        self.rid = self.create("alice", name="MG1655")
        self.a = self.client("alice")

    def choose(self, value, **kw):
        return self.post(self.a, "/me/copy-format", {"copy_format": value}, **kw)

    def test_the_account_page_offers_the_four_formats_and_marks_the_current_one(self):
        page = self.a.get("/me").text
        radios = tags(page, "input", name="copy_format")
        self.assertEqual([r["value"] for r in radios], ["link_name", "link", "id_name", "id"])
        self.assertEqual([r["value"] for r in radios if "checked" in r], ["link_name"])
        self.choose("id")
        self.assertEqual([r["value"] for r in tags(self.a.get("/me").text, "input", name="copy_format") if "checked" in r], ["id"])

    def test_the_choice_changes_what_the_buttons_copy_and_follows_the_account_to_other_browsers(self):
        r = self.choose("id_name")
        self.assertEqual((r.status_code, r.headers["location"]), (303, "/me#copying"))
        for client in (self.a, self.client("alice")):
            b = tags(client.get("/?q=MG1655").text, "button", class_="copybtn")[0]
            self.assertEqual(b["data-copy-text"], f"{self.rid} MG1655")
            self.assertNotIn("data-copy-html", b)                       # no link, nothing to make clickable
        self.assertEqual(tags(self.client("bob").get("/?q=MG1655").text, "button", class_="copybtn")[0]["data-copy-text"].startswith("["), True)

    def test_a_bad_value_and_a_missing_token_are_refused(self):
        self.assertEqual(self.choose("html please").status_code, 400)
        self.assertEqual(self.choose("id", token=False).status_code, 403)
        self.assertNotIn("copy_format", self.users.get("alice"))


class SearchEntry(Base):
    """Search has its own place in the menu and in the phone header (Scan sits next to it)."""

    def test_the_menu_starts_with_search_and_it_is_current_on_home_only(self):
        c = self.client("alice")
        nav = re.search(r"<nav.*?</nav>", c.get("/").text, re.S).group(0)
        self.assertRegex(nav, r'<nav[^>]*>\s*<a class="navsearch" href="/" aria-current="page"><svg[^>]*>.*?</svg>Search</a>')
        other = re.search(r"<nav.*?</nav>", c.get("/t/strain").text, re.S).group(0)
        self.assertRegex(other, r'<a class="navsearch" href="/"><svg')
        self.assertNotIn('aria-current="page">Search', other)

    def test_the_phone_header_has_search_before_the_menu_button_on_every_page_after_scan(self):
        c = self.client("alice")
        for url in ("/", "/?q=zebra", "/t/strain"):
            head = re.search(r'<div class="side-head">.*?</div>', c.get(url).text, re.S).group(0)
            self.assertRegex(head, r'<a class="headsearch" href="/"[^>]*aria-label="Search"[^>]*><svg.*?</svg></a><button type="button" class="menu-toggle"', url)

    def test_on_home_the_header_button_puts_the_cursor_in_the_search_box(self):
        js = read("results.js")
        self.assertIn("a.headsearch", js)
        self.assertRegex(js, r'classList\.contains\("homesearch"\)')
        self.assertIn("homesearch", self.client("alice").get("/").text)

    def test_the_icon_is_grey_like_the_scan_one(self):
        self.assertRegex(read("style.css"), r"\.headsearch \.ico\{[^}]*color:var\(--muted\)")

    def test_signed_out_pages_have_neither(self):
        page = self.client().get("/login").text
        self.assertNotIn("navsearch", page)
        self.assertNotIn("headsearch", page)

    def test_the_header_button_is_for_phones_only(self):
        css = read("style.css")
        self.assertRegex(css, r"\.headscan,\.headsearch\{display:none\}")
        self.assertRegex(css, r"(?s)@media \(max-width:900px\)\{.*?\.headsearch\{display:inline-flex")


class Help(Base):
    def test_the_help_page_explains_the_keys_and_copying(self):
        page = html.unescape(self.client("alice").get("/help").text)
        self.assertIn('id="keys"', page)
        self.assertIn('href="#keys"', page)
        section = page.split('id="keys"')[1].split("<h2", 1)[0]
        for word in ("Option", "Esc", "Copy", "account"):
            self.assertIn(word, section)


if __name__ == "__main__":
    unittest.main()
