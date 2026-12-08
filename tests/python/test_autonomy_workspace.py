import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "desktop" / "app"))
from autonomy_workspace import WorkspaceError, WorkspaceExecutor


class WorkspaceExecutorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "tests").mkdir()
        self.exec = WorkspaceExecutor(str(self.root))
    def tearDown(self):
        self.tmp.cleanup()

    def test_atomic_write_readback_and_backup(self):
        first = self.exec.write_file("src/main.py", "print('one')\n")
        self.assertTrue(first["verified"])
        second = self.exec.write_file("src/main.py", "print('two')\n")
        self.assertTrue(second["backup"])
        self.assertEqual(self.exec.read_file("src/main.py")["text"], "print('two')\n")
        rollback = self.exec.rollback_write(second)
        self.assertTrue(rollback["rolled_back"])
        self.assertEqual(self.exec.read_file("src/main.py")["text"], "print('one')\n")

    def test_parent_traversal_and_absolute_paths_rejected(self):
        for path in ("../outside.txt", str(self.root / "outside.txt"), ""):
            with self.subTest(path=path), self.assertRaises(WorkspaceError):
                self.exec.write_file(path, "bad")

    def test_write_verification_and_file_limit(self):
        with self.assertRaises(WorkspaceError):
            self.exec.write_file("big.txt", "x" * 1_000_001)

    def test_fixed_test_runner(self):
        (self.root / "tests" / "test_ok.py").write_text("import unittest\nclass T(unittest.TestCase):\n def test_ok(self): self.assertTrue(True)\n")
        result = self.exec.run_tests()
        self.assertTrue(result["passed"], result["output"])

    def test_diff_check_is_fixed_and_shell_free(self):
        result = self.exec.git_diff_check()
        self.assertIn("returncode", result)


    def test_backup_manifest_preserves_original_state_across_retries(self):
        (self.root / "existing.txt").write_text("original")
        first = self.exec.write_file("existing.txt", "new content", backup_key="run-a-step-1")
        retry = self.exec.write_file("existing.txt", "new content", backup_key="run-a-step-1")
        self.assertTrue(retry["recovered_existing_write"])
        self.assertEqual(first["backup"], retry["backup"])
        self.assertTrue(self.exec.rollback_write(retry)["rolled_back"])
        self.assertEqual((self.root / "existing.txt").read_text(), "original")

        created = self.exec.write_file("new.txt", "new content", backup_key="run-b-step-1")
        retry_created = self.exec.write_file("new.txt", "new content", backup_key="run-b-step-1")
        self.assertTrue(retry_created["recovered_existing_write"])
        self.assertTrue(self.exec.rollback_write(retry_created)["rolled_back"])
        self.assertFalse((self.root / "new.txt").exists())


    def test_retry_refuses_to_overwrite_external_change(self):
        (self.root / "conflict.txt").write_text("original")
        self.exec.write_file("conflict.txt", "autonomous value", backup_key="run-c-step-1")
        (self.root / "conflict.txt").write_text("external edit")
        with self.assertRaises(WorkspaceError):
            self.exec.write_file("conflict.txt", "autonomous value", backup_key="run-c-step-1")
        self.assertEqual((self.root / "conflict.txt").read_text(), "external edit")


    def test_protected_metadata_and_key_files_are_blocked(self):
        for path in (".env", ".git/config", ".ssh/id_rsa", "certs/private.pem", ".npmrc"):
            with self.subTest(path=path), self.assertRaises(WorkspaceError):
                self.exec.read_file(path)


if __name__ == "__main__":
    unittest.main()
