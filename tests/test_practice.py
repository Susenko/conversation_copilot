import os
import tempfile
import unittest
from pathlib import Path

from app.practice.workspace import MAX_BYTES, FileWatcher


class FileWatcherTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "task.md"
        self.texts, self.errors = [], []
        self.watcher = FileWatcher(self.path, self.texts.append, self.errors.append)

    def save(self, data):
        self.path.write_bytes(data if isinstance(data, bytes) else data.encode())
        self.watcher.check()

    def test_reports_each_new_text_once(self):
        self.save("first\n")
        self.watcher.check()
        self.save("second")
        self.assertEqual(self.texts, ["first", "second"])

    def test_missing_or_empty_file_is_silent(self):
        self.watcher.check()
        self.save("  \n")
        self.assertEqual((self.texts, self.errors), ([], []))

    def test_editor_replacing_the_file_is_noticed(self):
        self.save("old")
        other = self.path.with_suffix(".tmp")
        other.write_text("new")
        os.replace(other, self.path)
        self.watcher.check()
        self.assertEqual(self.texts, ["old", "new"])

    def test_bad_files_are_reported_once(self):
        self.save(b"\xff\xfe\xff")
        self.watcher.check()
        self.save("x" * (MAX_BYTES + 1))
        self.assertEqual((self.texts, len(self.errors)), ([], 2))


if __name__ == "__main__":
    unittest.main()
