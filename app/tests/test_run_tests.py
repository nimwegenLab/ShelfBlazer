"""``run_tests.py --changed``: which test files a set of changed paths calls for."""
import importlib.util, os, pathlib, subprocess, tempfile, unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("run_tests", ROOT / "run_tests.py")
rt = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rt)

APP = "app/shelfblazer_app/"
EVERY = {f"{suite}/{name}" for suite, name in rt.test_files([])}
BACKUP = {"app/tests/test_backup_archive.py", "app/tests/test_backup_push.py"}


def names(*paths):
    picked, _ = rt.select(list(paths))
    return {p.rsplit("/", 1)[1][len("test_"):-len(".py")] for p in picked}


GUARDS = {"boundaries", "version", "generic_text", "visibility_matrix"}


class Select(unittest.TestCase):
    def test_nothing_changed_runs_nothing(self):
        self.assertEqual(rt.select([]), (set(), None))

    def test_the_core_runs_everything_but_the_backup_tests(self):
        picked, why = rt.select(["packages/shelfblazer/store.py"])
        self.assertEqual(picked, EVERY - BACKUP)
        self.assertEqual(why, "packages/shelfblazer/store.py")

    def test_a_path_that_is_not_listed_runs_everything(self):
        for path in (APP + "web.py", APP + "templates/base.html", APP + "static/new.js", APP + "new_feature.py", "Dockerfile",
                     "app/pyproject.toml", "run_tests.py"):
            with self.subTest(path):
                self.assertEqual(rt.select([path]), (EVERY - BACKUP, path))

    def test_deploy_adds_the_backup_tests(self):
        self.assertEqual(names("deploy/backup-push.sh"), GUARDS | {"backup_archive", "backup_push"})
        self.assertEqual(rt.select(["packages/shelfblazer/store.py", "deploy/backup-push.sh"])[0], EVERY)

    def test_a_feature_runs_its_own_tests_the_guards_and_the_source_checks(self):
        self.assertEqual(names(APP + "move.py"), GUARDS | {"move_app", "collections_app", "ids", "permissions"})
        self.assertIsNone(rt.select([APP + "move.py"])[1])

    def test_a_template_adds_the_help_check_of_the_pages(self):
        self.assertEqual(names(APP + "templates/move.html"), GUARDS | {"move_app", "collections_app", "help_app"})

    def test_a_static_file_runs_the_tests_that_name_it(self):
        picked = names(APP + "static/checks.js")
        self.assertEqual(picked, GUARDS | {"checks_app", "ids"})
        self.assertIn("look", names(APP + "static/themes/some-theme.css"))

    def test_documents_run_the_guards(self):
        self.assertEqual(names("private/planning/notes-of-no-test.md"), GUARDS)

    def test_a_changed_test_file_runs_with_the_files_that_import_it(self):
        self.assertEqual(names("app/tests/test_format.py"), GUARDS | {"format"})
        self.assertTrue({"mcp_app", "maintenance_app"} <= names("app/tests/test_mcp_app.py"))
        self.assertIn("checks", names("packages/tests/helpers.py"))

    def test_a_removed_test_file_is_left_out(self):
        self.assertEqual(names("app/tests/test_gone.py"), GUARDS)


class Rules(unittest.TestCase):
    """The lists in run_tests.py name files that exist: a renamed module or test fails here."""

    def test_every_listed_file_exists(self):
        stems = {name[len("test_"):-len(".py")] for _, name in rt.test_files([])}
        self.assertEqual(set(rt.GUARDS) - stems, set())
        for paths, tests in rt.FEATURES:
            self.assertEqual(set(tests.split()) - stems, set(), paths)
            for path in paths.split():
                self.assertTrue((ROOT / APP / path).exists(), path)


class Changed(unittest.TestCase):
    def test_edits_new_files_and_commits_since_a_point(self):
        with tempfile.TemporaryDirectory() as tmp:
            def git(*args):
                subprocess.run(["git", "-C", tmp, "-c", "user.name=t", "-c", "user.email=t@t", *args], check=True, capture_output=True)

            def write(name, text):
                with open(os.path.join(tmp, name), "w") as fh:
                    fh.write(text)

            git("init", "-q", "-b", "main")
            write("a", "1"), write("old", "1")
            git("add", "-A"), git("commit", "-qm", "one")
            self.assertEqual(rt.changed_paths("HEAD", tmp), [])
            write("a", "2")
            write("new é", "1")
            git("mv", "old", "renamed")
            self.assertEqual(rt.changed_paths("HEAD", tmp), ["a", "new é", "old", "renamed"])
            git("add", "-A"), git("commit", "-qm", "two")
            self.assertEqual(rt.changed_paths("HEAD~1", tmp), ["a", "new é", "old", "renamed"])
            with self.assertRaises(SystemExit):
                rt.changed_paths("no-such-point", tmp)


if __name__ == "__main__":
    unittest.main()
