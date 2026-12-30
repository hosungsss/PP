"""Child processes that can be cancelled and never outlive their deadline.

``run`` accepts the subset of ``subprocess.run`` arguments used by the app. Differences:

- the whole process tree is stopped on timeout or cancellation (the CLIs start helper processes that
  would otherwise keep the output pipe open and block the caller);
- it honours the Token active in the current thread, so a job deadline or a user cancellation reaches
  every nested command without passing arguments through each layer.

Cancelled derives from BaseException on purpose: the callers turn ordinary exceptions into "connection
failed, retry", and a cancellation must not be reported or retried as a failure.
"""
import contextlib
import contextvars
import os
import signal
import subprocess
import threading
import time

PIPE, DEVNULL, STDOUT = subprocess.PIPE, subprocess.DEVNULL, subprocess.STDOUT
CalledProcessError, TimeoutExpired = subprocess.CalledProcessError, subprocess.TimeoutExpired
CREATE_NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
POLL = .1
REAP = 5


class Cancelled(BaseException):
    """The current job was cancelled by the user or ran past its deadline."""


class Token:
    """Cancellation flag with an optional deadline, shared by one job and everything it starts."""

    def __init__(self, timeout=None, clock=time.monotonic):
        self._event = threading.Event()
        self._clock = clock
        self._deadline = None if timeout is None else clock() + timeout

    def cancel(self):
        self._event.set()

    def remaining(self):
        return float('inf') if self._deadline is None else self._deadline - self._clock()

    @property
    def cancelled(self):
        return self._event.is_set() or self.remaining() <= 0

    def check(self):
        if self.cancelled:
            raise Cancelled()


_token: contextvars.ContextVar[Token | None] = contextvars.ContextVar('ppalli_job', default=None)


@contextlib.contextmanager
def scope(token):
    """Make ``token`` the active one for the current thread."""
    mark = _token.set(token)
    try:
        yield token
    finally:
        _token.reset(mark)


def check():
    token = _token.get()
    if token is not None:
        token.check()


def _kill_tree(proc):
    if os.name == 'nt':
        with contextlib.suppress(OSError, subprocess.SubprocessError):
            subprocess.run(['taskkill', '/PID', str(proc.pid), '/T', '/F'], stdin=DEVNULL, stdout=DEVNULL, stderr=DEVNULL,
                           timeout=REAP, creationflags=CREATE_NO_WINDOW)
    else:
        with contextlib.suppress(OSError):
            os.killpg(proc.pid, signal.SIGKILL)
    with contextlib.suppress(OSError):
        proc.kill()
    try:
        proc.communicate(timeout=REAP)
    except (subprocess.TimeoutExpired, ValueError, OSError):
        for pipe in (proc.stdin, proc.stdout, proc.stderr):
            if pipe:
                with contextlib.suppress(OSError):
                    pipe.close()


def run(args, *, input=None, timeout=None, check=False, **kwargs):
    token = _token.get()
    if token is not None:
        token.check()
    if input is not None:
        kwargs['stdin'] = PIPE
    if os.name != 'nt':
        kwargs.setdefault('start_new_session', True)
    end = None if timeout is None else time.monotonic() + timeout
    proc = subprocess.Popen(args, **kwargs)
    try:
        while True:
            left = float('inf') if end is None else end - time.monotonic()
            if left <= 0:
                raise subprocess.TimeoutExpired(proc.args, timeout or 0)
            wait = min(left, POLL) if token is not None else (None if end is None else left)
            try:
                out, err = proc.communicate(input, timeout=wait)
                break
            except subprocess.TimeoutExpired:
                if token is not None:
                    token.check()
    except BaseException:
        _kill_tree(proc)
        raise
    if check and proc.returncode:
        raise subprocess.CalledProcessError(proc.returncode, proc.args, output=out, stderr=err)
    return subprocess.CompletedProcess(proc.args, proc.returncode, out, err)


def check_output(args, **kwargs):
    return run(args, stdout=PIPE, check=True, **kwargs).stdout
