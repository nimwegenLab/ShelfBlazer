"""The record query (shelfblazer/query.py): one selection used by lists, the home search and the picker, always within what the viewer may see."""
import json, os, unittest

from shelfblazer import ids
from shelfblazer.query import Query, select, sequence_field
from shelfblazer.search import Index

from helpers import ALICE, BOB, ROOT, Base


class Select(Base):
    def setUp(self):
        super().setUp()
        self.index = Index(self.store, lambda u: None)
        self.store.set_archived(self.a[0], ALICE, True)

    def ids(self, viewer, **kw):
        recs, owners = select(self.store, self.index, viewer, Query(**kw))
        return {r["id"] for r in recs}, owners

    def test_a_type_without_filters_is_every_active_record(self):
        got, owners = self.ids(BOB, type="strain")
        self.assertEqual(got, set(self.a[1:] + self.b))
        self.assertEqual(owners, {"alice", "bob"})

    def test_archived_records_only_when_asked_and_only_for_whom_may_see_them(self):
        self.assertNotIn(self.a[0], self.ids(ALICE, type="strain")[0])
        self.assertIn(self.a[0], self.ids(ALICE, type="strain", archived=True)[0])     # the creator
        self.assertIn(self.a[0], self.ids(ROOT, type="strain", archived=True)[0])      # an administrator
        self.assertNotIn(self.a[0], self.ids(BOB, type="strain", archived=True)[0])    # nobody else
        self.assertNotIn(self.a[0], self.ids(BOB, text="a0", archived=True)[0])        # also when searching

    def test_owner_filter_keeps_the_owner_list_of_all_matches(self):
        got, owners = self.ids(BOB, type="strain", owner="bob")
        self.assertEqual(got, set(self.b))
        self.assertEqual(owners, {"alice", "bob"})

    def test_text_search_keeps_relevance_order_and_types_narrow(self):
        recs, _ = select(self.store, self.index, BOB, Query(text=self.b[1]))
        self.assertEqual(recs[0]["id"], self.b[1])
        self.assertEqual(self.ids(BOB, text="px")[0], {self.p})
        self.assertEqual(self.ids(BOB, text="px", types=frozenset({"strain"}))[0], set())
        self.assertEqual(self.ids(BOB, types=frozenset({"plasmid"}))[0], {self.p})

    def test_a_hidden_type_is_never_selected(self):
        path = os.path.join(self.repo, "config", "types", "plasmid.yaml")
        with open(path) as fh:
            sch = json.load(fh)
        sch["permissions"] = {"read": "admin"}
        self.store.save_schema("plasmid", sch, ROOT)
        self.assertEqual(self.ids(BOB, text="px")[0], set())
        self.assertEqual(self.ids(BOB, type="plasmid")[0], set())
        self.assertEqual(self.ids(ROOT, type="plasmid")[0], {self.p})

    def test_sequence_search_needs_the_type_setting(self):
        self.assertIsNone(sequence_field(self.store, "strain"))
        self.assertIsNone(sequence_field(self.store, "nope"))
        got, _ = self.ids(BOB, type="strain", text="g", sequence=True)                # no sequence field: an ordinary search
        self.assertEqual(got, set(self.a[1:] + self.b))


class IdLists(Base):
    """A list of IDs or ranges in a list's search returns exactly those records, in ID order."""

    def setUp(self):
        super().setUp()
        self.index = Index(self.store, lambda u: None)
        self.strains = sorted(self.a + self.b, key=lambda rid: ids.parse(rid).number)

    def found(self, text, **kw):
        recs, _ = select(self.store, self.index, BOB, Query(type="strain", text=text, **kw))
        return [r["id"] for r in recs]

    def test_numbers_ranges_and_full_ids(self):
        n = [ids.parse(rid).number for rid in self.strains]
        prefix = ids.parse(self.strains[0]).prefix
        self.assertEqual(self.found(f"{n[0]},{n[2]},{n[3]}"), [self.strains[0], self.strains[2], self.strains[3]])
        self.assertEqual(self.found(f"{n[0]}, {n[2]}-{n[4]}"), [self.strains[0]] + self.strains[2:5])
        self.assertEqual(self.found(f"{prefix}-{n[3]}..{prefix}-{n[1]}"), self.strains[1:4])       # reversed: same range, ID order
        self.assertEqual(self.found(f"{n[0]}, 9999"), [self.strains[0]])                           # a missing ID is simply absent

    def test_other_filters_still_apply(self):
        n = [ids.parse(rid).number for rid in self.strains]
        self.store.set_archived(self.b[0], BOB, True)                                              # archived by its creator, who searches
        self.assertNotIn(self.b[0], self.found(f"{n[0]}-{n[4]}"))
        self.assertIn(self.b[0], self.found(f"{n[0]}-{n[4]}", archived=True))
        self.assertEqual(self.found(f"{n[0]}-{n[4]}", owner="bob", archived=True), self.b)

    def test_across_types_only_full_ids_make_a_list(self):
        n = [ids.parse(rid).number for rid in self.strains]
        prefix = ids.parse(self.strains[0]).prefix
        recs, _ = select(self.store, self.index, BOB, Query(text=f"{prefix}-{n[0]}..{n[1]}, {self.p}", collection="any"))
        self.assertEqual([r["id"] for r in recs], [self.p] + self.strains[:2])                    # grouped by type, in ID order
        recs, _ = select(self.store, self.index, BOB, Query(text=f"{n[0]}, {n[1]}", collection="any"))
        self.assertNotEqual({r["id"] for r in recs}, set(self.strains[:2]))                       # bare numbers: an ordinary search

    def test_another_types_ids_find_nothing_and_plain_words_search_as_before(self):
        self.assertEqual(self.found("PL-1..PL-9"), [])
        self.assertEqual(self.found("a1"), [self.a[1]])


if __name__ == "__main__":
    unittest.main()
