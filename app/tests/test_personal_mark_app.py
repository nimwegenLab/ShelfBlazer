"""Personal IDs are marked on pages (class ``personal`` and whose it is on hover), so that PL-P3 is not read as PL-3 (idlabels.py)."""
import unittest

from shelfblazer_app import idlabels
from test_app import Base

MINE, THEIRS = "PL-P3~UAAAAAAA", "PL-P3~UBBBBBBB"


class Mark(unittest.TestCase):
    def page(self, html, name="Bob B"):
        return idlabels.labels(html, "UAAAAAAA", lambda uid: name)

    def test_every_kind_of_id_element_is_marked(self):
        for tag, cls in (("a", "rid"), ("code", "rid"), ("span", "idtag"), ("span", "rid muted")):
            self.assertEqual(self.page(f'<{tag} class="{cls}">{MINE}</{tag}>'), f'<{tag} class="{cls} personal" title="In your collection">PL-P3</{tag}>')

    def test_someone_elses_names_the_owner_and_the_address_stays(self):
        self.assertEqual(self.page(f'<a class="rid" href="/r/{THEIRS}">{THEIRS}</a>'),
                         f'<a class="rid personal" href="/r/{THEIRS}" title="In Bob B&#x27;s collection">PL-P3[Bob B]</a>')

    def test_lab_ids_and_other_elements_are_left_alone(self):
        for html in ('<a class="rid" href="/r/PL-3">PL-3</a>', f'<a href="/r/{MINE}">open</a>', '<code class="rid">~</code>'):
            self.assertEqual(self.page(html), html)

    def test_a_display_name_is_never_read_as_markup(self):
        shown = self.page(f'<a class="rid">{THEIRS}</a><p title="{THEIRS}">see {THEIRS}</p>', name='<b x="1">')
        self.assertNotIn("<b", shown)
        self.assertIn("PL-P3[&lt;b x=&quot;1&quot;&gt;]", shown)


class Pages(Base):
    def test_a_personal_record_page_is_marked_and_a_lab_one_is_not(self):
        from test_collections_app import PLASMID
        self.store.save_schema("plasmid", dict(PLASMID, permissions={"personal": "all"}), self.users.get("root"))
        alice = self.users.get("alice")
        mine = self.store.create("plasmid", alice, "mine", {}, personal=True)
        lab = self.create("alice", "plasmid", name="shared")
        c = self.client("alice")
        self.assertIn('<span class="idtag personal" title="In your collection">PL-P1</span>', c.get(f"/r/{mine}").text)
        self.assertNotIn(" personal\"", c.get(f"/r/{lab}").text)


if __name__ == "__main__":
    unittest.main()
