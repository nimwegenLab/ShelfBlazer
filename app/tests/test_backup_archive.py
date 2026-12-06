"""deploy/backup-archive.sh and restore-archive.sh: an encrypted archive that restores completely, and time-limited retention.
Needs git, tar and gpg; the attachment checks need git-lfs."""
import datetime, os, pathlib, shutil, subprocess, tempfile, unittest

DEPLOY = pathlib.Path(__file__).resolve().parents[2] / "deploy"
BACKUP, RESTORE, PULL = DEPLOY / "backup-archive.sh", DEPLOY / "restore-archive.sh", DEPLOY / "pull-archive.sh"
MARKER = b"SECRET-MARKER-4711"
RECIPIENT = "backup-test@example.invalid"
GIT_ENV = dict(GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t", GIT_TERMINAL_PROMPT="0")


def have(*tools):
    return all(shutil.which(t) for t in tools)


@unittest.skipUnless(have("git", "tar", "gpg"), "git, tar and gpg are needed")
class ArchiveTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.tmp.name)
        self.gnupg = tempfile.mkdtemp(prefix="g", dir="/tmp")          # short path: gpg's agent socket must fit in it
        os.chmod(self.gnupg, 0o700)
        self.env = dict(os.environ, GNUPGHOME=self.gnupg, **GIT_ENV)
        subprocess.run(["gpg", "--batch", "--pinentry-mode", "loopback", "--passphrase", "", "--quick-generate-key",
                        f"Backup Test <{RECIPIENT}>", "default", "default", "never"], check=True, capture_output=True, env=self.env)
        self.home = self.root / "home"
        data = self.data = self.home / "data"
        (self.home / "instance").mkdir(parents=True)
        (self.home / "instance" / "secret.key").write_bytes(MARKER)
        (self.home / "instance" / "users.json").write_text('{"users": {}}')
        data.mkdir()
        self.git(data, "init", "-q", "-b", "main")
        self.lfs = have("git-lfs")
        if self.lfs:
            (data / ".gitattributes").write_text("data/files/** filter=lfs diff=lfs merge=lfs -text\n")
            self.git(data, "lfs", "install", "--local")
        (data / "a.md").write_text("one\n")
        (data / "data" / "files" / "IT-1").mkdir(parents=True)
        self.attachment = os.urandom(150_000)
        (data / "data" / "files" / "IT-1" / "a.bin").write_bytes(self.attachment)
        self.git(data, "add", "-A")
        self.git(data, "commit", "-q", "-m", "first")
        (data / "a.md").write_text("two\n")
        self.git(data, "commit", "-q", "-am", "second")
        self.dest = self.root / "dest"

    def tearDown(self):
        subprocess.run(["gpgconf", "--kill", "all"], env=self.env, capture_output=True)
        shutil.rmtree(self.gnupg, ignore_errors=True)
        self.tmp.cleanup()

    def git(self, repo, *args):
        return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True, env=self.env).stdout

    def backup_to(self, dest, **extra):
        env = {**self.env, "GPG_RECIPIENT": RECIPIENT, **extra}
        return subprocess.run(["bash", str(BACKUP), str(self.home), str(dest)], capture_output=True, text=True, env=env)

    def backup(self, **extra):
        return self.backup_to(self.dest, **extra)

    def archives(self):
        return sorted(p.name for p in self.dest.glob("shelfblazer-*.tar.gz.gpg"))

    def test_the_archive_is_encrypted_and_restores_everything(self):
        r = self.backup()
        self.assertEqual(r.returncode, 0, r.stderr)
        (archive,) = list(self.dest.glob("shelfblazer-*.tar.gz.gpg"))
        self.assertNotIn(MARKER, archive.read_bytes())                                    # the session key is not readable in it
        self.assertEqual(archive.stat().st_mode & 0o777, 0o600)
        self.assertTrue((self.dest / "last-archive").exists())
        restored = self.root / "restored"
        r = subprocess.run(["bash", str(RESTORE), str(archive), str(restored)], capture_output=True, text=True, env=self.env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual((restored / "instance" / "secret.key").read_bytes(), MARKER)
        self.assertEqual(self.git(restored / "data", "log", "--format=%s").split(), self.git(self.data, "log", "--format=%s").split())
        self.assertEqual(self.git(restored / "data", "status", "--porcelain"), "")
        self.assertEqual((restored / "data" / "a.md").read_text(), "two\n")
        if self.lfs:                                                                      # the real file, not an LFS pointer
            self.assertEqual((restored / "data" / "data" / "files" / "IT-1" / "a.bin").read_bytes(), self.attachment)

    def test_it_works_when_started_outside_any_git_repository(self):
        # cron and a forced ssh command start in a home folder; "git bundle verify" alone needs a repository around it
        env = {**self.env, "GPG_RECIPIENT": RECIPIENT, "GIT_CEILING_DIRECTORIES": str(self.root.parent)}
        r = subprocess.run(["bash", str(BACKUP), str(self.home), "-"], capture_output=True, env=env, cwd=self.root)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(r.stdout)

    def test_retention_keeps_recent_and_first_of_month_archives(self):
        today = datetime.datetime.now(datetime.timezone.utc).date()
        def first_of_month(months_back):
            y, m = today.year, today.month - months_back
            while m < 1:
                y, m = y - 1, m + 12
            return datetime.date(y, m, 1)
        old_daily = today - datetime.timedelta(days=45)
        if old_daily.day == 1:
            old_daily -= datetime.timedelta(days=1)
        names = {"recent": today - datetime.timedelta(days=5), "old_daily": old_daily,
                 "old_first": first_of_month(3), "ancient_first": first_of_month(15)}
        self.dest.mkdir()
        for d in names.values():
            (self.dest / f"shelfblazer-{d}.tar.gz.gpg").write_bytes(b"x")
        self.assertEqual(self.backup().returncode, 0)
        left = set(self.archives())
        self.assertIn(f"shelfblazer-{names['recent']}.tar.gz.gpg", left)
        self.assertIn(f"shelfblazer-{names['old_first']}.tar.gz.gpg", left)
        self.assertNotIn(f"shelfblazer-{names['old_daily']}.tar.gz.gpg", left)
        self.assertNotIn(f"shelfblazer-{names['ancient_first']}.tar.gz.gpg", left)
        self.assertIn(f"shelfblazer-{today}.tar.gz.gpg", left)

    @unittest.skipUnless(have("rsync"), "rsync is needed")
    def test_a_remote_destination_gets_the_archive_and_the_retention(self):
        # a stand-in for ssh that drops the host name and runs the rest here: "localhost:DIR" then means DIR on this machine
        fake = self.root / "fakessh"
        fake.write_text('#!/bin/sh\nshift\nexec "$@"\n')
        fake.chmod(0o755)
        today = datetime.datetime.now(datetime.timezone.utc).date()
        old = today - datetime.timedelta(days=45)
        if old.day == 1:
            old -= datetime.timedelta(days=1)
        self.dest.mkdir()
        (self.dest / f"shelfblazer-{old}.tar.gz.gpg").write_bytes(b"x")
        (self.dest / "unrelated.txt").write_text("keep me")
        r = self.backup_to(f"localhost:{self.dest}", RSYNC_RSH=str(fake))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.archives(), [f"shelfblazer-{today}.tar.gz.gpg"])            # uploaded; the expired one removed over there
        self.assertTrue((self.dest / "unrelated.txt").exists())                           # nothing else touched
        self.assertTrue((self.dest / "last-archive").exists())
        (archive,) = list(self.dest.glob("shelfblazer-*.tar.gz.gpg"))
        self.assertNotIn(MARKER, archive.read_bytes())
        restored = self.root / "restored"
        r = subprocess.run(["bash", str(RESTORE), str(archive), str(restored)], capture_output=True, text=True, env=self.env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual((restored / "instance" / "secret.key").read_bytes(), MARKER)

    @unittest.skipUnless(have("rsync"), "rsync is needed")
    def test_a_failing_remote_is_reported(self):
        r = self.backup_to("localhost:/nonexistent-dir/x", RSYNC_RSH="false")
        self.assertNotEqual(r.returncode, 0)

    def fake_ssh(self):
        # a stand-in for ssh: drops the host name, then runs the command given, or the one the "server" forces (FORCED)
        fake = self.root / "fakessh"
        fake.write_text('#!/bin/sh\nshift\nexec sh -c "${FORCED:-$*}"\n')
        fake.chmod(0o755)
        return str(fake)

    def pull(self, dest, **extra):
        env = {**self.env, "PULL_SSH": self.fake_ssh(), **extra}
        return subprocess.run(["bash", str(PULL), "somehost", str(dest)], capture_output=True, text=True, env=env)

    def test_stdout_mode_streams_nothing_but_a_restorable_archive(self):
        env = {**self.env, "GPG_RECIPIENT": RECIPIENT}
        r = subprocess.run(["bash", str(BACKUP), str(self.home), "-"], capture_output=True, env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn(MARKER, r.stdout)
        archive = self.root / "streamed.tar.gz.gpg"
        archive.write_bytes(r.stdout)
        restored = self.root / "restored"
        r = subprocess.run(["bash", str(RESTORE), str(archive), str(restored)], capture_output=True, text=True, env=self.env)
        self.assertEqual(r.returncode, 0, r.stderr)                                       # stdout held the archive and no stray text
        self.assertEqual((restored / "instance" / "secret.key").read_bytes(), MARKER)
        self.assertEqual((restored / "data" / "a.md").read_text(), "two\n")

    def test_pull_saves_the_archive_a_forced_command_produces_and_prunes(self):
        today = datetime.datetime.now(datetime.timezone.utc).date()
        old = today - datetime.timedelta(days=45)
        if old.day == 1:
            old -= datetime.timedelta(days=1)
        self.dest.mkdir()
        (self.dest / f"shelfblazer-{old}.tar.gz.gpg").write_bytes(b"x")
        forced = f"GPG_RECIPIENT={RECIPIENT} GNUPGHOME={self.gnupg} bash {BACKUP} {self.home} -"
        r = self.pull(self.dest, FORCED=forced)                                           # no PULL_COMMAND: the server decides
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.archives(), [f"shelfblazer-{today}.tar.gz.gpg"])
        self.assertTrue((self.dest / "last-archive").exists())
        (archive,) = list(self.dest.glob("shelfblazer-*.tar.gz.gpg"))
        # the size reported is the file's length: disk usage can still read 0 just after writing on a network file system
        self.assertEqual((self.dest / "last-archive").read_text().split()[2:], [str((archive.stat().st_size + 1023) // 1024), "KB"])
        restored = self.root / "restored"
        r = subprocess.run(["bash", str(RESTORE), str(archive), str(restored)], capture_output=True, text=True, env=self.env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual((restored / "instance" / "secret.key").read_bytes(), MARKER)

    def test_pull_keeps_nothing_from_a_failed_or_empty_transfer(self):
        self.assertNotEqual(self.pull(self.dest, FORCED="echo partial; exit 3").returncode, 0)   # ssh/command failure
        self.assertNotEqual(self.pull(self.dest, FORCED="true").returncode, 0)                     # login refused / nothing sent
        self.assertEqual(self.archives(), [])
        self.assertEqual([p.name for p in self.dest.iterdir()], [])                                # no partial file left behind

    def test_refuses_without_a_usable_recipient(self):
        r = subprocess.run(["bash", str(BACKUP), str(self.home), str(self.dest)], capture_output=True, text=True, env=self.env)
        self.assertNotEqual(r.returncode, 0)
        r = self.backup(GPG_RECIPIENT="nobody@example.invalid")
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(self.archives(), [])

    def test_restore_refuses_a_used_target(self):
        self.assertEqual(self.backup().returncode, 0)
        (archive,) = list(self.dest.glob("shelfblazer-*.tar.gz.gpg"))
        used = self.root / "used"
        used.mkdir()
        (used / "x").write_text("x")
        r = subprocess.run(["bash", str(RESTORE), str(archive), str(used)], capture_output=True, text=True, env=self.env)
        self.assertNotEqual(r.returncode, 0)


if __name__ == "__main__":
    unittest.main()
