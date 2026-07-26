import fcntl
import json
import logging
import os
import signal
import subprocess
import time
from pathlib import Path
from typing import TextIO


logger = logging.getLogger("gif-slowmode.instance")


class SingleInstance:
    def __init__(self, pid_file: str | Path, project_directory: str | Path) -> None:
        self.pid_file = Path(pid_file)
        self.lock_file = self.pid_file.with_suffix(f"{self.pid_file.suffix}.lock")
        self.project_directory = str(Path(project_directory).resolve())
        self.lock_handle: TextIO | None = None

    def acquire(self) -> None:
        self.pid_file.parent.mkdir(parents=True, exist_ok=True)
        lock_handle = self.lock_file.open("a+", encoding="utf-8")

        try:
            fcntl.flock(lock_handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            record = self._read_record()
            if not self._record_matches_process(record):
                lock_handle.close()
                raise RuntimeError(
                    "Another instance holds the bot lock, but its process could not be "
                    "verified. Remove the PID and lock files only after confirming no bot "
                    "process is running."
                )

            old_pid = int(record["pid"])
            logger.info("Stopping previous GIF Slowmode process %s", old_pid)
            self._terminate(old_pid, str(record["signature"]))
            self._wait_for_lock(lock_handle)

        self.lock_handle = lock_handle
        self._write_record()

    def release(self) -> None:
        if self.lock_handle is None:
            return

        record = self._read_record()
        if record and record.get("pid") == os.getpid():
            self.pid_file.unlink(missing_ok=True)
        fcntl.flock(self.lock_handle, fcntl.LOCK_UN)
        self.lock_handle.close()
        self.lock_handle = None

    def _wait_for_lock(self, lock_handle: TextIO) -> None:
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            try:
                fcntl.flock(lock_handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return
            except BlockingIOError:
                time.sleep(0.1)
        lock_handle.close()
        raise RuntimeError("The previous bot instance did not release its lock")

    def _terminate(self, pid: int, signature: str) -> None:
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            return

        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            if self._process_signature(pid) != signature:
                return
            time.sleep(0.1)

        if self._process_signature(pid) == signature:
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass

    def _read_record(self) -> dict | None:
        try:
            record = json.loads(self.pid_file.read_text(encoding="utf-8"))
        except (FileNotFoundError, OSError, json.JSONDecodeError):
            return None
        return record if isinstance(record, dict) else None

    def _record_matches_process(self, record: dict | None) -> bool:
        if not record or record.get("project_directory") != self.project_directory:
            return False
        try:
            pid = int(record["pid"])
            signature = str(record["signature"])
        except (KeyError, TypeError, ValueError):
            return False
        return self._process_signature(pid) == signature

    def _write_record(self) -> None:
        pid = os.getpid()
        signature = self._process_signature(pid)
        if signature is None:
            raise RuntimeError("Could not identify the current bot process")
        record = {
            "pid": pid,
            "project_directory": self.project_directory,
            "signature": signature,
        }
        self.pid_file.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")

    @staticmethod
    def _process_signature(pid: int) -> str | None:
        result = subprocess.run(
            ["ps", "-p", str(pid), "-o", "lstart=", "-o", "command="],
            capture_output=True,
            text=True,
            check=False,
        )
        signature = result.stdout.strip()
        return signature or None
