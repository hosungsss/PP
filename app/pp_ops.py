"""Opt-in aggregate diagnostics. No free-form fields."""

import json, os, sys, time, sqlite3
from functools import wraps
from filelock import Timeout

ENABLED = os.getenv("PP_METRICS") == "1"
HELP = {
    "auth": "계정에서 다시 로그인하고 구독·사용 한도를 확인하세요.",
    "full": "교환 폴더 용량을 확보한 뒤 기존 전송에서 재시도하세요.",
    "locked": "다른 창을 닫고 잠금이 풀린 뒤 다시 시도하세요.",
    "offline": "인터넷 연결을 복구하세요. 실패 시 기존 전송에서 재시도하세요.",
    "error": "전송 내역과 연결 설정을 확인하세요.",
}


def classify(exc):
    if isinstance(exc, Timeout):
        return "locked"
    if isinstance(exc, (ConnectionError, TimeoutError)):
        return "offline"
    msg = str(exc).lower()
    if getattr(exc, "errno", None) in (28, 122) or any(
        k in msg for k in ("quota", "용량", "저장 공간", "disk is full")
    ):
        return "full"
    if "locked" in msg or "잠금" in msg:
        return "locked"
    if any(k in msg for k in ("로그인", "구독", "401", "token expired", "사용 한도")):
        return "auth"
    if "네트워크" in msg or "인터넷" in msg:
        return "offline"
    return "error"


def emit(op, code, elapsed, depth=0):
    if not ENABLED:
        return
    if type(op) is not str or op not in ("search", "verify", "pump", "post", "adapter"):
        return
    if type(code) is not str or (code != "ok" and code not in HELP):
        return
    if any(type(x) is not int or not 0 <= x < 2**63 for x in (elapsed, depth)):
        return
    event = dict(op=op, code=code, us=elapsed)
    if op == "pump":
        event["queued"] = depth
    try:
        sys.stderr.write(json.dumps(event) + "\n")
    except Exception:
        pass


def measured(op):
    def wrap(fn):
        @wraps(fn)
        def run(self, *args, **kwargs):
            if not ENABLED:
                return fn(self, *args, **kwargs)
            start = time.perf_counter_ns()
            code = "ok"
            try:
                return fn(self, *args, **kwargs)
            except Exception as exc:
                code = classify(exc)
                raise
            finally:
                try:
                    depth = (
                        sum(
                            1
                            for r in self.v.d["sent"].values()
                            if r.get("stage") in ("post", "adapter")
                        )
                        if op == "pump"
                        else 0
                    )
                    emit(op, code, (time.perf_counter_ns() - start) // 1000, depth)
                except Exception:
                    pass

        return run

    return wrap


def doctor():
    import importlib, platform, tempfile
    from pathlib import Path

    ok = True
    print(platform.system(), platform.python_version(), sqlite3.sqlite_version)
    for name in (
        "tkinter",
        "PIL",
        "nacl.public",
        "cryptography.hazmat.primitives.ciphers.aead",
        "filelock",
        "keyring",
    ):
        try:
            importlib.import_module(name)
        except Exception:
            print(name, "설치 확인 필요")
            ok = False
        else:
            print(name, "OK")
    try:
        with tempfile.TemporaryDirectory() as tmp:
            db = sqlite3.connect(Path(tmp) / "probe")
            try:
                if db.execute("pragma journal_mode=wal").fetchone()[0] != "wal":
                    raise RuntimeError()
                db.execute("create virtual table probe using fts5(body)")
            finally:
                db.close()
        print("WAL/FTS5 OK")
    except Exception:
        print("임시 폴더 쓰기 권한과 SQLite WAL/FTS5 지원을 확인하세요.")
        ok = False
    return 0 if ok else 1
