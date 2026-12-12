import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import chdir, closing
from pathlib import Path
from unittest.mock import patch

from aoc_bot.benchmark_sandbox import _initialize_profile, isolated_command


class BenchmarkIsolationTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.profile = self.root / "profile"
        self.profile.mkdir()
        self.work = self.root / "trial"
        self.work.mkdir()
        self.enterContext(chdir(self.work))
        self.enterContext(patch.dict(os.environ, XDG_DATA_HOME=str(self.root)))

    def test_no_fallback_to_host(self):
        with (
            patch("shutil.which", return_value=None),
            self.assertRaisesRegex(ValueError, "Bubblewrap"),
        ):
            isolated_command(self.profile, "test/model", "/bin/sh")

    def test_profile_excludes_solution_history_and_other_logins(self):
        store = self.root / "opencode/opencode.db"
        store.parent.mkdir()
        with closing(sqlite3.connect(store)) as db:
            db.executescript("""
                CREATE TABLE migration(version INTEGER);
                INSERT INTO migration VALUES(1);
                CREATE TABLE credential(integration_id TEXT);
                INSERT INTO credential VALUES('opencode'), ('other');
                CREATE TABLE session_message(body TEXT);
                INSERT INTO session_message VALUES('prior solution');
            """)
        _initialize_profile(self.profile, "opencode-go/deepseek-v4.1-flash")
        with closing(sqlite3.connect(self.profile / ".local/share/opencode/opencode.db")) as db:
            self.assertEqual(db.execute("SELECT * FROM session_message").fetchall(), [])
            self.assertEqual(db.execute("SELECT * FROM credential").fetchall(), [("opencode",)])
            self.assertEqual(db.execute("SELECT * FROM migration").fetchall(), [(1,)])

    @unittest.skipUnless(
        sys.platform == "linux"
        and shutil.which("bwrap")
        and os.getenv("AOC_SOLVER_SANDBOX") != "process",
        "Needs Linux Bubblewrap",
    )
    def test_absolute_solution_paths_are_hidden(self):
        original = self.root / "solutions/2026/8/part1.py"
        original.parent.mkdir(parents=True)
        original.write_text("previous solution")
        fake = self.root / "opencode"
        fake.write_text(f"""#!/bin/sh
set -eu
test "$1" = --standalone
test ! -e '{original}'
test ! -e /work/solutions
test ! -e '/proc/1/root{original}'
mkdir solutions
echo fresh >solutions/part1.py
""")
        fake.chmod(0o700)
        subprocess.run(
            isolated_command(self.profile, "test/model", str(fake)), check=True, timeout=10
        )
        self.assertEqual((self.work / "solutions/part1.py").read_text(), "fresh\n")
        self.assertEqual(original.read_text(), "previous solution")
