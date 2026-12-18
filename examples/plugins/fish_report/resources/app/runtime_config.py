"""File helpers for FishReport's local event catalogue."""
import json, os
if os.name == "nt": import msvcrt
else: import fcntl
import os
import tempfile
from contextlib import contextmanager
from pathlib import Path

@contextmanager
def file_lock(path):
    with Path(path).open("a+b") as stream:
        stream.seek(0)
        msvcrt.locking(stream.fileno(), msvcrt.LK_LOCK, 1) if os.name=="nt" else fcntl.flock(stream,fcntl.LOCK_EX)
        try:
            yield
        finally:
            stream.seek(0)
            msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1) if os.name=="nt" else fcntl.flock(stream,fcntl.LOCK_UN)

def atomic_write_json(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        tmp = Path(stream.name)
    try:
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)
