"""People take their places in the order their accounts were made; the app turns a place into a colour (design section 21: who is who)."""
import os, tempfile, unittest

from shelfblazer.auth import Users


class Places(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.users = Users(os.path.join(self.tmp.name, "users.json"))

    def test_the_places_follow_the_order_the_accounts_were_made_in(self):
        late = self.users.create("late", "Late", created="2022-05-01T09:00:00")
        first = self.users.create("first", "First", created="2019-01-01T09:00:00")
        middle = self.users.create("middle", "Middle", created="2020-06-01T09:00:00")
        self.assertEqual(self.users.places(), {first: 0, middle: 1, late: 2})

    def test_accounts_made_in_the_same_second_are_ordered_by_their_id_so_it_is_always_the_same(self):
        ids = [self.users.create(name, name, created="2021-01-01T09:00:00") for name in ("a1", "b2", "c3")]
        places = self.users.places()
        self.assertEqual(sorted(places.values()), [0, 1, 2])
        self.assertEqual(sorted(ids, key=places.get), sorted(ids))
        self.assertEqual(self.users.places(), places)

    def test_a_new_account_takes_the_next_place_and_moves_nobody(self):
        a = self.users.create("anna", "Anna", created="2020-01-01T09:00:00")
        b = self.users.create("berta", "Berta", created="2020-02-01T09:00:00")
        before = self.users.places()
        c = self.users.create("carla", "Carla", created="2021-01-01T09:00:00")
        after = self.users.places()
        self.assertEqual({a: after[a], b: after[b]}, {a: before[a], b: before[b]})
        self.assertEqual(after[c], 2)

    def test_an_erased_person_has_no_place(self):
        self.users.create("boss", "Boss", role="admin", password="a long enough password", created="2018-01-01T09:00:00")      # someone must stay in charge
        a = self.users.create("anna", "Anna", created="2020-01-01T09:00:00")
        b = self.users.create("berta", "Berta", created="2020-02-01T09:00:00")
        self.users.erase("anna")
        self.assertNotIn(a, self.users.places())
        self.assertIn(b, self.users.places())
