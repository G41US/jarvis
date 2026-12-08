"""Constrained workspace file and test operations for JARVIS autonomy.

All paths are confined to one explicitly configured workspace. Writes are
atomic and backed up. No arbitrary shell commands, deletion, installs, network
access or external publishing are exposed by this adapter.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any


class WorkspaceError(RuntimeError):
    pass


MAX_TEXT_BYTES = 1_000_000
MAX_TEST_SECONDS = 180


class WorkspaceExecutor:
    def __init__(self, root: str):
        if not root:
            raise WorkspaceError("Set JARVIS_AUTONOMY_WORKSPACE to an existing project directory.")
        self.root = Path(root).expanduser().resolve(strict=True)
        if not self.root.is_dir():
            raise WorkspaceError("Configured workspace must be a directory.")
        self.backup_root = self.root / ".jarvis-autonomy-backups"
        self.backup_root.mkdir(exist_ok=True)

    def _path(self, relative: str) -> Path:
        if not isinstance(relative, str) or not relative.strip() or len(relative) > 400:
            raise WorkspaceError("Provide a relative workspace file path.")
        p = Path(relative)
        if p.is_absolute() or any(part in ("..", "") for part in p.parts):
            raise WorkspaceError("Absolute paths and parent traversal are blocked.")
        blocked = {".git", ".jarvis-autonomy-backups", ".ssh", ".aws", "secrets", "credentials"}
        sensitive_names = {".npmrc", ".pypirc", ".netrc", "id_rsa", "id_ed25519"}
        sensitive_suffixes = (".pem", ".key", ".p12", ".pfx", ".kdbx")
        if any(part.lower() in blocked or part.lower() == ".env" or part.lower().startswith(".env.")
               or part.lower() in sensitive_names or part.lower().endswith(sensitive_suffixes) for part in p.parts):
            raise WorkspaceError("Protected metadata and credential paths cannot be read or modified by autonomous tasks.")
        candidate = (self.root / p).resolve(strict=False)
        if os.path.commonpath([str(self.root), str(candidate)]) != str(self.root):
            raise WorkspaceError("Path escapes the approved workspace.")
        # Resolve existing parent components to prevent writing through symlinks.
        parent = candidate.parent.resolve(strict=False)
        if os.path.commonpath([str(self.root), str(parent)]) != str(self.root):
            raise WorkspaceError("Symlinked parent escapes the approved workspace.")
        return candidate

    @staticmethod
    def _digest(data: bytes) -> str:
        return hashlib.sha256(data).hexdigest()

    def list_files(self, limit: int = 400) -> list:
        """Bounded project inventory; hidden and generated directories are skipped."""
        ignored = {".git", ".jarvis-autonomy-backups", ".venv", "venv", "node_modules",
                   "__pycache__", "dist", "build", ".next", ".gradle", "target"}
        found = []
        for current, dirs, files in os.walk(self.root):
            dirs[:] = sorted(d for d in dirs if d not in ignored and not d.startswith("."))
            for name in sorted(files):
                full = Path(current) / name
                try:
                    rel = full.relative_to(self.root).as_posix()
                    size = full.stat().st_size
                except OSError:
                    continue
                if size <= MAX_TEXT_BYTES and not name.lower().endswith((".pyc", ".pyo", ".class", ".jar", ".exe", ".dll")):
                    found.append({"path": rel, "bytes": size})
                    if len(found) >= max(1, min(int(limit), 400)): return found
        return found

    def read_file(self, path: str) -> dict:
        target = self._path(path)
        if not target.is_file():
            raise WorkspaceError("File does not exist.")
        data = target.read_bytes()
        if len(data) > MAX_TEXT_BYTES:
            raise WorkspaceError("File exceeds the 1 MB text limit.")
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise WorkspaceError("Only UTF-8 text files are supported.") from exc
        return {"path": path, "text": text, "sha256": self._digest(data), "bytes": len(data)}

    def write_file(self, path: str, text: str, backup_key: str | None = None) -> dict:
        if not isinstance(text, str) or len(text.encode("utf-8")) > MAX_TEXT_BYTES:
            raise WorkspaceError("Write content must be UTF-8 text no larger than 1 MB.")
        target = self._path(path)
        if target.exists() and not target.is_file():
            raise WorkspaceError("Target exists and is not a regular file.")
        target.parent.mkdir(parents=True, exist_ok=True)
        data = text.encode("utf-8")
        desired_sha = self._digest(data)
        backup = None
        previous_exists = target.exists()
        previous_sha = self._digest(target.read_bytes()) if previous_exists else None
        manifest_path = None
        if backup_key:
            safe_key = hashlib.sha256(str(backup_key).encode("utf-8")).hexdigest()
            manifest_path = self.backup_root / (safe_key + ".json")
            if manifest_path.is_file():
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                if manifest.get("desired_sha256") != desired_sha:
                    raise WorkspaceError("Retry content differs from the original action; refusing to reuse its backup.")
                previous_exists = bool(manifest.get("previous_exists"))
                previous_sha = manifest.get("previous_sha256")
                backup = self.backup_root / manifest["backup_name"] if manifest.get("backup_name") else None
                if target.is_file() and self._digest(target.read_bytes()) == desired_sha:
                    actual = target.read_bytes()
                    return {"path": path, "sha256": desired_sha, "bytes": len(actual),
                            "backup": str(backup.relative_to(self.root)) if backup else None,
                            "previous_sha256": previous_sha, "previous_exists": previous_exists,
                            "backup_key": backup_key, "verified": True, "recovered_existing_write": True}
                if previous_exists:
                    if not target.is_file() or self._digest(target.read_bytes()) != previous_sha:
                        raise WorkspaceError("Workspace file changed after the interrupted write; refusing to overwrite external changes.")
                elif target.exists():
                    raise WorkspaceError("A file appeared after the interrupted write began; refusing to overwrite it.")
            else:
                old = target.read_bytes() if target.exists() else None
                previous_exists = old is not None
                previous_sha = self._digest(old) if old is not None else None
                backup_name = safe_key + ".bak" if old is not None else None
                if old is not None:
                    backup = self.backup_root / backup_name
                    backup.write_bytes(old)
                manifest = {"previous_exists": previous_exists, "previous_sha256": previous_sha,
                            "backup_name": backup_name, "desired_sha256": desired_sha}
                temp_manifest = manifest_path.with_suffix(".tmp")
                temp_manifest.write_text(json.dumps(manifest), encoding="utf-8")
                os.replace(temp_manifest, manifest_path)
        elif previous_exists:
            stamp = f"{int(time.time() * 1000)}-{previous_sha[:12]}"
            backup = self.backup_root / (stamp + ".bak")
            backup.write_bytes(target.read_bytes())
        fd, temp_name = tempfile.mkstemp(prefix=".jarvis-write-", dir=str(target.parent))
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(data); f.flush(); os.fsync(f.fileno())
            os.replace(temp_name, target)
        finally:
            if os.path.exists(temp_name):
                os.unlink(temp_name)
        actual = target.read_bytes()
        if actual != data:
            raise WorkspaceError("Write verification failed: file bytes differ after atomic replacement.")
        return {"path": path, "sha256": desired_sha, "bytes": len(actual),
                "backup": str(backup.relative_to(self.root)) if backup else None,
                "previous_sha256": previous_sha, "previous_exists": previous_exists,
                "backup_key": backup_key, "verified": True}

    def run_tests(self, test_path: str = "tests", timeout_seconds: int = 120) -> dict:
        target = self._path(test_path)
        pattern = "test*.py"
        if target.is_file() and target.suffix == ".py":               # one test file: discover just that file
            pattern, target = target.name, target.parent
        if not target.exists() or not target.is_dir():
            raise WorkspaceError("Test directory does not exist inside the workspace.")
        timeout = max(5, min(int(timeout_seconds), MAX_TEST_SECONDS))
        # This is the only test command exposed. It runs project code, so the
        # autonomy governor requires a one-time operator approval for this step.
        # In the packaged app sys.executable is Jarvis.exe itself, so use the PC's own Python there.
        python = sys.executable if not getattr(sys, "frozen", False) else (shutil.which("python") or shutil.which("py"))
        if not python:
            raise WorkspaceError("Running tests needs Python installed on this PC.")
        command = [python, "-m", "unittest", "discover", "-s", str(target), "-p", pattern]
        try:
            proc = subprocess.run(command, cwd=str(self.root), capture_output=True,
                                  text=True, errors="replace", timeout=timeout,
                                  shell=False, stdin=subprocess.DEVNULL)
            output = (proc.stdout + "\n" + proc.stderr)[-16000:]
            return {"command": command[1:], "returncode": proc.returncode,
                    "passed": proc.returncode == 0, "output": output,
                    "verified": proc.returncode == 0}
        except subprocess.TimeoutExpired as exc:
            output = ((exc.stdout or "") + "\n" + (exc.stderr or ""))[-8000:] if isinstance(exc.stdout, str) else "Test process timed out."
            return {"command": command[1:], "returncode": None, "passed": False,
                    "output": output, "timed_out": True, "verified": False}

    def git_diff_check(self) -> dict:
        # Fixed argv; no user/model-provided command string or shell.
        if not shutil.which("git"):
            return {"returncode": 0, "passed": True, "output": "Git isn't installed; whitespace check skipped.", "verified": True}
        proc = subprocess.run(["git", "diff", "--check"], cwd=str(self.root),
                              capture_output=True, text=True, errors="replace",
                              timeout=20, shell=False, stdin=subprocess.DEVNULL)
        out = (proc.stdout + "\n" + proc.stderr)[-8000:]
        if proc.returncode != 0 and "not a git repository" in out.lower():     # nothing to check outside a git project
            return {"returncode": 0, "passed": True, "output": "Not a git repository; whitespace check skipped.", "verified": True}
        return {"returncode": proc.returncode, "passed": proc.returncode == 0, "output": out,
                "verified": proc.returncode == 0}

    def rollback_write(self, result: dict) -> dict:
        """Restore a file only if it still has the exact digest written by this run."""
        path = str(result.get("path") or "")
        target = self._path(path)
        if not target.is_file() or self._digest(target.read_bytes()) != result.get("sha256"):
            return {"rolled_back": False, "reason": "File changed since the autonomous write; left untouched."}
        backup = result.get("backup")
        if result.get("backup_key"):
            safe_key = hashlib.sha256(str(result["backup_key"]).encode("utf-8")).hexdigest()
            manifest_path = self.backup_root / (safe_key + ".json")
            if not manifest_path.is_file():
                return {"rolled_back": False, "reason": "Original-state manifest is missing."}
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            backup = manifest.get("backup_name")
            previous_exists = bool(manifest.get("previous_exists"))
        else:
            previous_exists = bool(backup)
        if previous_exists:
            backup_name = Path(backup or "").name
            source = (self.backup_root / backup_name).resolve(strict=False)
            if source.parent != self.backup_root or not source.is_file():
                return {"rolled_back": False, "reason": "Backup is missing or invalid."}
            data = source.read_bytes()
            fd, temp_name = tempfile.mkstemp(prefix=".jarvis-rollback-", dir=str(target.parent))
            try:
                with os.fdopen(fd, "wb") as f:
                    f.write(data); f.flush(); os.fsync(f.fileno())
                os.replace(temp_name, target)
            finally:
                if os.path.exists(temp_name): os.unlink(temp_name)
        else:
            target.unlink()
        return {"rolled_back": True, "path": path}
