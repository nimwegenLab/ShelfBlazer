#!/usr/bin/env python3
"""Run both test suites with one process per test file, several at a time. Same tests, same flags as the two
`unittest discover` commands in the README, only faster on a machine with several cores.

    .venv/bin/python run_tests.py              # everything, one process per core
    .venv/bin/python run_tests.py -j 4         # at most 4 at a time
    .venv/bin/python run_tests.py import look  # only test files whose name contains "import" or "look"
    .venv/bin/python run_tests.py --changed    # what the uncommitted changes call for
    .venv/bin/python run_tests.py --since main # the same, also counting the commits since "main" (any git point)

--changed follows the lists below. A change to one web feature runs that feature's tests and a few checks that look at the whole
project. A change to the core, to shared page code or to any path that is not listed runs everything, except the backup tests,
which run no product code and are added when deploy/ changes. It can miss a side effect: run everything before a release.

Every test builds its own temporary folder and git repository, so files do not share state and can run side by side.
Exit status 0 only when every file passed. The output of a failing file is printed in full at the end."""
import argparse, os, re, shutil, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor, as_completed

ROOT = os.path.dirname(os.path.abspath(__file__))
SUITES = ("packages/tests", "app/tests")
APP = "app/shelfblazer_app/"
GUARDS = ("boundaries", "version", "generic_text", "visibility_matrix")      # run with every --changed selection
BACKUP = ("backup_archive", "backup_push")                                   # test the scripts in deploy/, nothing else
# (files under app/shelfblazer_app, the test files they call for, without "test_" and ".py"). List a new test file here.
FEATURES = (
    ("accounts.py templates/me.html templates/_me_tabs.html templates/login.html templates/signup.html",
     "app security_app users_admin_app collections_app permissions_app help_app"),
    ("bookings.py templates/booking.html templates/booking_change.html templates/my_bookings.html static/bookings.js",
     "bookings_app visibility_matrix permissions_app help_app"),
    ("bulk.py templates/bulk.html templates/bulk_result.html",
     "bulk_app archive_app collections_app computed_app home_app import_app permissions_app places_app privacy_app"),
    ("cli.py", "cli collections_app maintenance_app privacy_app"),
    ("export.py templates/export.html", "export_app collections_app"),
    ("files.py", "filefield_app files_app permissions_app privacy_app security_app"),
    ("format.py", "format list_display_app"),
    ("help.py templates/help.html templates/admin_help.html", "help_app results_keys_app"),
    ("lists.py templates/list.html templates/home.html",
     "home_app list_display_app live_app results_keys_app toolbar_app seqsearch_app picture_app personal_mark_app "
     "menu_markup_app look collections_app archive_app permissions_app privacy_app"),
    ("mcp_server.py mcp_tools.py templates/me_assistant.html", "mcp_app cli help_app maintenance_app"),
    ("move.py templates/move.html", "move_app collections_app"),
    ("records.py templates/record.html templates/_record.html templates/form.html templates/version.html",
     "app addable_app archive_app checks_app computed_app filefield_app files_app history_app picker picture_app places_app "
     "owner_app personal_mark_app prefix_app collections_app permissions_app privacy_app security_app"),
    ("records_import.py templates/import_upload.html templates/import_map.html templates/import_preview.html "
     "templates/import_result.html templates/_import_nav.html", "import_app collections_app maintenance_app"),
    ("scan.py templates/scan.html templates/scan_link.html templates/_scan_dialog.html templates/_scan_ui.html "
     "static/scan.js static/vendor", "scan_app home_app addable_app picker"),
    ("types_admin.py templates/admin_type.html templates/admin_types.html",
     "types_admin_app collections_app filefield_app help_app import_app menu_markup_app permissions_app privacy_app"),
    ("users_admin.py templates/admin_users.html templates/admin_user_entries.html templates/reset_link.html",
     "users_admin_app app collections_app help_app maintenance_app menu_markup_app types_admin_app"),
)


def test_files(words):
    out = []
    for suite in SUITES:
        for name in sorted(os.listdir(os.path.join(ROOT, suite))):
            if name.startswith("test_") and name.endswith(".py") and (not words or any(w in name for w in words)):
                out.append((suite, name))
    # the biggest files first, so a long one does not start last and hold everything up
    return sorted(out, key=lambda sf: -os.path.getsize(os.path.join(ROOT, *sf)))


def changed_paths(since="HEAD", root=ROOT):
    """The paths that differ from ``since`` (committed or not), with new files; a renamed file counts under both names."""
    out = set()
    for args in (("diff", "--name-only", "--no-renames", "-z", since, "--"), ("ls-files", "--others", "--exclude-standard", "-z")):
        p = subprocess.run(["git", "-C", root, *args], capture_output=True, text=True)
        if p.returncode:
            sys.exit(f"git could not list the changes since {since!r}: {p.stderr.strip()}")
        out.update(filter(None, p.stdout.split("\0")))
    return sorted(out)


def select(paths):
    """(test files to run for these changed paths, the first path that calls for everything or None)."""
    if not paths:
        return set(), None
    files = {name[len("test_"):-len(".py")]: f"{suite}/{name}" for suite, name in test_files([])}
    texts = {}
    for stem, path in files.items():
        with open(os.path.join(ROOT, path), encoding="utf-8") as fh:
            texts[stem] = fh.read()
    picked, everything = set(), None

    def want(*stems):
        picked.update(files[s] for s in stems if s in files)

    def mentioning(name):
        found = [s for s, text in texts.items() if s != "run_tests" and name in text]    # test_run_tests only names files to check this
        want(*found)
        return bool(found)

    def importers(module):
        found, todo = set(), [module]
        while todo:
            line = re.compile(rf"^(from|import) {re.escape(todo.pop())}\b", re.M)
            for stem, text in texts.items():
                if stem not in found and line.search(text):
                    found.add(stem)
                    todo.append("test_" + stem)
        want(*found)

    for path in paths:
        folder, name = os.path.split(path)
        known = True
        if path.startswith("deploy/"):
            want(*BACKUP)
        elif folder in SUITES and name.endswith(".py"):
            if path in files.values():
                picked.add(path)
            importers(name[:-len(".py")])
        elif path.startswith(APP):
            rel = path[len(APP):]
            listed = [tests for group, tests in FEATURES if any(rel == f or rel.startswith(f + "/") for f in group.split())]
            for tests in listed:
                want(*tests.split())
            known = bool(listed)
            if rel.startswith("static/"):
                known = mentioning(rel.split("/")[1]) or known
            if rel.endswith(".py"):
                want("ids", "permissions")          # they read the product's source files
            elif rel.endswith(".js"):
                want("ids")
            elif rel.startswith("templates/"):
                want("help_app")                    # it reads every template
        elif name.endswith(".md") or path.startswith(("docs/", "private/", ".claude/")) or path in ("LICENSE", ".gitignore"):
            mentioning(name)
        else:
            known = False
        if not known and everything is None:
            everything = path
    want(*GUARDS)
    if everything:
        picked.update(path for stem, path in files.items() if stem not in BACKUP)
    return picked, everything


def real_git_dir():
    """The folder of the real git on a Mac where ``git`` is the /usr/bin/git shim, else None.
    The shim starts the real git through xcrun, which adds about 11 ms to every call; every record a test creates costs three calls,
    so the suite loses about a third of its CPU time to it. Only the tests' own processes are pointed at the real one."""
    if sys.platform != "darwin" or shutil.which("git") != "/usr/bin/git":
        return None
    try:
        found = subprocess.run(["xcrun", "--find", "git"], capture_output=True, text=True, timeout=20).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None
    return os.path.dirname(found) if found and os.path.isfile(found) and os.path.realpath(found) != os.path.realpath("/usr/bin/git") else None


GIT_DIR = real_git_dir()
ENV = dict(os.environ, PATH=GIT_DIR + os.pathsep + os.environ.get("PATH", "")) if GIT_DIR else None


def run_one(suite, name):
    start = time.monotonic()
    p = subprocess.run([sys.executable, "-W", "error::ResourceWarning", "-m", "unittest", "discover", "-s", suite, "-p", name],
                       cwd=ROOT, capture_output=True, text=True, env=ENV)
    text = p.stdout + p.stderr
    m = re.search(r"^Ran (\d+) tests?", text, re.M)
    return dict(path=f"{suite}/{name}", ok=p.returncode == 0, n=int(m.group(1)) if m else 0, seconds=time.monotonic() - start, output=text)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("-j", "--jobs", type=int, default=os.cpu_count() or 2, help="test files run at the same time (default: number of cores)")
    ap.add_argument("words", nargs="*", help="only test files whose name contains one of these words")
    ap.add_argument("--changed", action="store_true", help="only what the uncommitted changes call for")
    ap.add_argument("--since", metavar="REF", help="like --changed, also counting the commits since this git point")
    a = ap.parse_args(argv)
    files = test_files(a.words)
    if a.changed or a.since:
        if a.words:
            ap.error("give words or --changed/--since, not both")
        since = a.since or "HEAD"
        paths = changed_paths(since)
        if not paths:
            print(f"nothing changed since {since}: no test to run (--since REF also counts commits)")
            return 0
        picked, why = select(paths)
        files = [sf for sf in test_files([]) if "/".join(sf) in picked]
        note = ""
        if why:
            note = f" ({'everything' if len(files) == len(test_files([])) else 'all but the backup tests'}, because of {why})"
        print(f"{len(paths)} changed file(s): running {len(files)} of {len(test_files([]))} test files{note}", flush=True)
    if not files:
        print("no test file matches", file=sys.stderr)
        return 2
    if GIT_DIR:
        print(f"git: using {GIT_DIR}/git (the /usr/bin/git shim is slower)", flush=True)
    start, results = time.monotonic(), []
    with ThreadPoolExecutor(max_workers=max(1, a.jobs)) as pool:
        for fut in as_completed([pool.submit(run_one, s, n) for s, n in files]):
            r = fut.result()
            results.append(r)
            print(f"{'ok  ' if r['ok'] else 'FAIL'}  {r['path']:<45} {r['n']:>4} tests  {r['seconds']:6.1f} s", flush=True)
    failed = [r for r in results if not r["ok"]]
    for r in failed:
        print(f"\n{'=' * 70}\n{r['path']}\n{'=' * 70}\n{r['output'].rstrip()}")
    total = sum(r["n"] for r in results)
    print(f"\n{total} tests in {len(results)} files, {time.monotonic() - start:.1f} s with {a.jobs} at a time: "
          + ("all passed" if not failed else f"{len(failed)} file(s) FAILED: " + ", ".join(r["path"] for r in failed)))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
