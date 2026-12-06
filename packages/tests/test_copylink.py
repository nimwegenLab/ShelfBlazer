"""What is put on the clipboard when a person copies a record's link (design 6, "Copying a record's link")."""
import os, tempfile, unittest

from shelfblazer import copylink
from shelfblazer.auth import Users


class Formats(unittest.TestCase):
    def texts(self, fmt, label="BS-12", rid="BS-12", name="MG1655 lacZ::gfp"):
        return copylink.texts(fmt, label, rid, name)

    def test_the_four_formats(self):
        plain, html = self.texts("link_name")
        self.assertEqual(plain, "[BS-12]({origin}/r/BS-12) MG1655 lacZ::gfp")
        self.assertEqual(html, '<a href="{origin}/r/BS-12">BS-12</a> MG1655 lacZ::gfp')
        plain, html = self.texts("link")
        self.assertEqual((plain, html), ("[BS-12]({origin}/r/BS-12)", '<a href="{origin}/r/BS-12">BS-12</a>'))
        self.assertEqual(self.texts("id_name"), ("BS-12 MG1655 lacZ::gfp", None))
        self.assertEqual(self.texts("id"), ("BS-12", None))

    def test_a_missing_name_leaves_no_trailing_space(self):
        self.assertEqual(self.texts("link_name", name="")[0], "[BS-12]({origin}/r/BS-12)")
        self.assertEqual(self.texts("id_name", name="  ")[0], "BS-12")

    def test_markdown_in_a_name_cannot_break_the_note(self):
        plain, _ = self.texts("link_name", name="a*b [c] `d` <e> f\\g")
        self.assertEqual(plain, "[BS-12]({origin}/r/BS-12) a\\*b \\[c\\] \\`d\\` \\<e\\> f\\\\g")
        self.assertEqual(self.texts("id_name", name="x_y")[0], "BS-12 x_y")                 # inside a word an underscore is harmless
        self.assertEqual(self.texts("id_name", name="_x_ y")[0], "BS-12 \\_x\\_ y")          # at the edge of a word it would make italics

    def test_html_in_a_name_is_escaped(self):
        _, html = self.texts("link_name", name='<b>"x"</b> & y')
        self.assertEqual(html, '<a href="{origin}/r/BS-12">BS-12</a> &lt;b&gt;&quot;x&quot;&lt;/b&gt; &amp; y')

    def test_someone_elses_personal_id_keeps_its_label_in_the_text_and_its_key_in_the_address(self):
        plain, html = self.texts("link", label="ST-P3[AG]", rid="ST-P3~U7F3K2QA")
        self.assertEqual(plain, "[ST-P3\\[AG\\]]({origin}/r/ST-P3~U7F3K2QA)")
        self.assertEqual(html, '<a href="{origin}/r/ST-P3~U7F3K2QA">ST-P3[AG]</a>')
        self.assertEqual(self.texts("id", label="ST-P3[AG]", rid="ST-P3~U7F3K2QA")[0], "ST-P3[AG]")

    def test_an_unknown_format_is_the_default(self):
        self.assertEqual(self.texts("nonsense"), self.texts(copylink.DEFAULT))
        self.assertEqual(self.texts(None), self.texts(copylink.DEFAULT))
        self.assertEqual(copylink.DEFAULT, "link_name")

    def test_every_format_has_a_label_for_the_account_page(self):
        self.assertEqual(list(copylink.LABELS), list(copylink.FORMATS))


class Preference(unittest.TestCase):
    def test_the_choice_is_stored_with_the_account(self):
        with tempfile.TemporaryDirectory() as d:
            users = Users(os.path.join(d, "users.json"))
            users.create("alice", "Alice A")
            self.assertEqual(copylink.format_of(users.get("alice")), "link_name")
            users.set_copy_format("alice", "id")
            self.assertEqual(copylink.format_of(users.get("alice")), "id")
            users.set_copy_format("alice", "link_name")
            self.assertNotIn("copy_format", users.get("alice"))           # the default is not stored
            with self.assertRaises(ValueError):
                users.set_copy_format("alice", "markdown please")
            with self.assertRaises(KeyError):
                users.set_copy_format("nobody", "id")
            self.assertEqual(copylink.format_of(None), "link_name")
            self.assertEqual(copylink.format_of({"copy_format": "garbage"}), "link_name")


if __name__ == "__main__":
    unittest.main()
