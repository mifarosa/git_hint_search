"""Tests for git_hint_search: pure helpers plus the collectors on a throwaway repo.

Run with: python -m unittest
"""
import os
import subprocess
import tempfile
import unittest

import git_hint_search as ghs


def sh(repo, *args):
    subprocess.run(["git", "-C", repo, *args], check=True, capture_output=True)


class HelperTests(unittest.TestCase):
    def test_parse_selection(self):
        self.assertEqual(ghs.parse_selection("1,3, 5-7", 10), [1, 3, 5, 6, 7])
        self.assertEqual(ghs.parse_selection("all", 3), [1, 2, 3])
        self.assertEqual(ghs.parse_selection("0,4,99,x", 5), [4])

    def test_pathspec(self):
        self.assertEqual(ghs.pathspec([], ""), [])
        self.assertEqual(ghs.pathspec([], "src"), ["--", "src"])
        self.assertEqual(ghs.pathspec([".py"], "src"), ["--", "src/*.py"])
        self.assertEqual(ghs.pathspec([".py", ".md"]), ["--", "*.py", "*.md"])

    def test_format_detection(self):
        self.assertEqual(ghs.format_from_bytes(b"\x89PNG\r\n"), "PNG image")
        self.assertEqual(ghs.format_from_bytes(b'{"a": 1}'), "Text, looks like JSON")
        self.assertEqual(ghs.format_from_bytes(b"print(1)", "x.py"), "Python source")
        self.assertEqual(ghs.format_from_bytes(b"\x00\x01"), "Binary (unknown)")

    def test_parse_commit_with_pipes_in_subject(self):
        c = ghs.parse_commit("abc|2024-01-01|Ada|fix a|b")
        self.assertEqual(c["subject"], "fix a|b")


class CollectorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        repo = cls.repo = cls.tmp.name
        sh(repo, "init", "-q")
        sh(repo, "config", "user.email", "t@example.com")
        sh(repo, "config", "user.name", "Tester")
        sh(repo, "config", "commit.gpgsign", "false")
        os.makedirs(os.path.join(repo, "db"))
        with open(os.path.join(repo, "db", "şema.sql"), "w", encoding="utf-8") as f:
            f.write("-- secret_marker table\nCREATE TABLE t (id int);\n")
        sh(repo, "add", "-A")
        sh(repo, "commit", "-q", "-m", "add schema")
        os.remove(os.path.join(repo, "db", "şema.sql"))
        sh(repo, "add", "-A")
        sh(repo, "commit", "-q", "-m", "drop schema")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_file_events_keep_non_ascii_paths(self):
        items = ghs.collect_file_events(self.repo, "şema", [])
        self.assertEqual([(i["kind"], i["path"]) for i in items],
                         [("ADDED", "db/şema.sql"), ("DELETED", "db/şema.sql")])

    def test_content_events_see_sql_comment_lines(self):
        # "-- secret_marker" removed shows up in the diff as "--- secret_marker":
        # it must count as content, not as a file header.
        items = ghs.collect_content_events(self.repo, "secret_marker", [])
        self.assertEqual(sorted((i["kind"], i["path"]) for i in items),
                         [("ADDED", "db/şema.sql"), ("REMOVED", "db/şema.sql")])

    def test_deleted_file_can_be_fetched(self):
        deleted = [i for i in ghs.collect_file_events(self.repo, "şema", []) if i["kind"] == "DELETED"][0]
        self.assertIn(b"secret_marker", ghs.fetch_content(self.repo, deleted))

    def test_scope_limits_search(self):
        self.assertEqual(ghs.collect_file_events(self.repo, "şema", ghs.pathspec([], "other")), [])

    def test_locate(self):
        top, scope = ghs.locate(os.path.join(self.repo, "."))
        self.assertEqual(os.path.realpath(top), os.path.realpath(self.repo))
        self.assertEqual(scope, "")


if __name__ == "__main__":
    unittest.main()
