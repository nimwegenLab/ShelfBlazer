"""A person has one colour wherever they appear: the first eight people to have an account never share one, and their avatar is the same
colour on every page and in the calendars of the bookings (design section 21: who is who)."""
from shelfblazer_app.views import hue_of, person_hue
from test_app import Base, tags


class Colours(Base):
    def test_the_first_eight_people_have_eight_different_colours_and_the_ninth_starts_again(self):
        for n in range(12):
            self.users.create(f"p{n:02d}", f"Person {n}", created=f"2001-01-{n + 1:02d}T09:00:00")          # earlier than everybody the tests made
        order = sorted(self.users.places(), key=self.users.places().get)
        hues = [person_hue(self.users, uid) for uid in order]
        self.assertEqual(sorted(hues[:8]), list(range(1, 9)))
        self.assertEqual(hues[8:12], hues[:4])

    def test_a_new_account_changes_the_colour_of_nobody(self):
        mine = {uid: person_hue(self.users, uid) for uid in self.users.places()}
        self.users.create("latecomer", "Late Comer", created="2999-01-01T09:00:00")
        self.assertEqual({uid: person_hue(self.users, uid) for uid in mine}, mine)

    def test_someone_without_an_account_any_more_keeps_a_colour_from_their_id(self):
        self.assertEqual(person_hue(self.users, "GONE1234"), hue_of("GONE1234"))

    def test_the_avatar_of_the_owner_and_the_one_in_the_menu_are_the_same_colour_for_the_same_person(self):
        rid = self.create("alice", name="mine")
        page = self.client("alice").get(f"/r/{rid}").text
        hues = {a["data-hue"] for a in tags(page, "span", class_="avatar")}
        self.assertEqual(hues, {str(person_hue(self.users, self.uid("alice")))})

    def test_the_list_and_the_start_page_agree_with_the_record_page(self):
        rid = self.create("bob", name="his")
        want = str(person_hue(self.users, self.uid("bob")))
        record = self.client("root").get(f"/r/{rid}").text
        owner = [a["data-hue"] for a in tags(record, "span", class_="avatar")]
        self.assertIn(want, owner)
        self.assertIn(want, [a["data-hue"] for a in tags(self.client("root").get("/t/strain").text, "span", class_="avatar")])
        self.assertIn(want, [a["data-hue"] for a in tags(self.client("root").get("/?q=his").text, "span", class_="avatar")])
