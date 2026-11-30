"""Read-only maintenance mode: only administrators change records, everyone else searches and reads and sees the message; switched on
the Users page or with `shelfblazer maintenance`, kept in instance/ (never in the data repository), enforced in the store (so the AI
assistant is covered too)."""
import contextlib, io, os, unittest
from unittest import mock

from test_app import Base
from test_mcp_app import McpBase
from shelfblazer import personal, readonly as maintenance
from shelfblazer.errors import ReadOnly
from shelfblazer_app import cli


class Mode(Base):
    def on(self, message="cleaning up, until 3 pm"):
        maintenance.switch_on(self.inst, message, self.uid("root"))

    def test_off_by_default_and_kept_outside_the_data_repository(self):
        self.assertIsNone(maintenance.read(self.inst))
        self.on()
        self.assertEqual(maintenance.read(self.inst)["message"], "cleaning up, until 3 pm")
        self.assertFalse(os.path.exists(os.path.join(self.repo, maintenance.FILE)))
        self.assertEqual(self.store.git("status", "--porcelain").strip(), "")
        self.assertTrue(maintenance.switch_off(self.inst))
        self.assertIsNone(maintenance.read(self.inst))
        self.assertFalse(maintenance.switch_off(self.inst))

    def test_an_unreadable_switch_counts_as_on(self):
        with open(maintenance.path(self.inst), "w") as fh:
            fh.write("{not json")
        self.assertIsNotNone(maintenance.read(self.inst))

    def test_members_read_and_search_but_cannot_change_anything(self):
        rid = self.create("alice", name="strain one")
        self.on()
        c = self.client("alice")
        home = c.get("/").text
        self.assertIn('class="flash readonly"', home)
        self.assertIn("Read-only for maintenance</strong>: cleaning up, until 3 pm", home)
        self.assertEqual(c.get(f"/r/{rid}").status_code, 200)
        self.assertIn(rid, c.get("/t/strain", params={"q": "strain one"}).text)
        for page in ("/t/strain/new", f"/r/{rid}/edit", "/t/strain/import"):              # stopped before the form: nothing typed is lost
            r = c.get(page)
            self.assertEqual(r.status_code, 503, page)
            self.assertIn("This page is for changes: it opens again when the maintenance has ended.", r.text)
        r = self.post(c, "/t/strain/new", {"name": "new one"})                # a form opened before the switch: refused, with the reason
        self.assertEqual(r.status_code, 503)
        self.assertIn("read-only for maintenance (cleaning up, until 3 pm)", r.text)
        r = self.post(c, f"/r/{rid}/archive", {"archived": "1"})
        self.assertEqual(r.status_code, 503)
        self.assertFalse(self.store.records[rid]["archived"])
        self.assertEqual(len([r for r in self.store.records.values() if r["type"] == "strain"]), 1)

    def test_the_store_refuses_every_kind_of_change(self):
        rid = self.create("alice")
        self.on()
        alice = self.users.get("alice")
        calls = [lambda: self.store.create("strain", alice, "x", {}),
                 lambda: self.store.update(rid, alice, "y", {}, "", self.version(rid)),
                 lambda: self.store.set_archived(rid, alice, True),
                 lambda: self.store.add_attachment(rid, alice, "a.txt", b"x"),
                 lambda: self.store.bulk_apply(alice, "strain", [rid], "archive"),
                 lambda: self.store.import_table(alice, "strain", ["name"], [["z"]], {"name": "name"}, dry_run=True),
                 lambda: self.store.add_place("Shelf 9", alice),
                 lambda: personal.apply_move(self.store, alice, [rid])]
        for call in calls:
            with self.assertRaises(ReadOnly):
                call()

    def test_administrators_keep_working_and_see_a_reminder(self):
        rid = self.create("alice")
        self.on()
        c = self.client("root")
        page = c.get("/t/strain/new")
        self.assertEqual(page.status_code, 200)
        self.assertIn("Read-only for everyone but administrators</strong>: cleaning up, until 3 pm", page.text)
        self.assertIn('href="/admin/users#maintenance">Turn it off', page.text)
        r = self.post(c, f"/r/{rid}/edit", {"name": "renamed", "version": self.version(rid)})
        self.assertEqual(r.status_code, 303, r.text[:300])
        self.assertEqual(self.store.records[rid]["name"], "renamed")

    def test_switched_on_and_off_on_the_users_page_by_administrators_only(self):
        c = self.client("root")
        self.assertIn('<h2 id="maintenance">Maintenance mode</h2>', c.get("/admin/users").text)
        r = self.post(c, "/admin/maintenance", {"message": "  checking   the import "})
        self.assertEqual(r.status_code, 303)
        mode = maintenance.read(self.inst)
        self.assertEqual((mode["message"], mode["by"]), ("checking the import", self.uid("root")))
        self.assertIn("by Root Admin", c.get("/admin/users").text)
        self.post(c, "/admin/maintenance", {"off": "1"})
        self.assertIsNone(maintenance.read(self.inst))
        self.assertEqual(self.post(self.client("alice"), "/admin/maintenance", {"message": "x"}).status_code, 403)
        self.assertIsNone(maintenance.read(self.inst))

    def test_the_account_and_sign_in_still_work(self):
        self.on()
        c = self.client("alice")                                    # signing in works
        self.assertEqual(c.get("/me").status_code, 200)
        self.assertIn('class="flash readonly"', self.client().get("/login").text)    # the sign-in page says it too

    def test_command_line(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            cli.main(["--instance", self.inst, "maintenance", "on", "curation", "until", "3", "pm"])
            cli.main(["--instance", self.inst, "maintenance", "status"])
            cli.main(["--instance", self.inst, "maintenance", "off"])
            cli.main(["--instance", self.inst, "maintenance", "status"])
        lines = out.getvalue().splitlines()
        self.assertIn("maintenance mode on", lines[0])
        self.assertTrue(lines[1].endswith(": curation until 3 pm"), lines[1])
        self.assertEqual(lines[2:], ["maintenance mode off", "maintenance mode off"])


class Assistant(McpBase):
    def test_the_assistant_reads_but_cannot_write(self):
        rid = self.create("alice")
        maintenance.switch_on(self.inst, "curation")
        rpc = self.rpc("alice")
        self.assertFalse(rpc.call("get_record", id=rid)[0])
        err, text = rpc.call("create_record", type="strain", name="new", fields={})
        self.assertTrue(err)
        self.assertIn("read-only for maintenance (curation)", text)
        self.assertIn("do not retry", text)


if __name__ == "__main__":
    unittest.main()
