"""Explicit in-process extension points for trusted integrations."""

from typing import Protocol


class Backend(Protocol):
    def answer(self, request_id: str, question: str) -> str: ...


class Mailbox(Protocol):
    def read(self, side: str, uid: str, *, at: int | None = None) -> dict: ...
    def write(self, side: str, packet: dict, *, sharded: bool = False) -> None: ...
    def names(self, side: str) -> set[str]: ...

    remote: bool


class MemoryMailbox:
    remote = False

    def __init__(self):
        self.items = {}

    def read(self, side, uid, *, at=None):
        from copy import deepcopy

        return deepcopy(self.items[side, uid])

    def write(self, side, packet, *, sharded=False):
        from copy import deepcopy

        key = side, packet["id"]
        if key in self.items:
            raise FileExistsError()
        self.items[key] = deepcopy(packet)

    def names(self, side):
        return {uid for folder, uid in self.items if folder == side}


class MockBackend:
    def answer(self, request_id, question):
        return "접수 완료"


def respond(backend: Backend, uid: str, question: str):
    from secure import require, valid, screen, review_reply

    require(valid(uid) and isinstance(question, str) and len(question) <= 10000)
    screen(question)
    result = backend.answer(uid, question)
    require(isinstance(result, str) and len(result) <= 50000)
    return review_reply(result)


def deliver(mailbox: Mailbox, packet: dict):
    """Write an already sealed request, checking an existing copy on every attempt."""
    from automatic import put
    from secure import require, valid

    require(mailbox.remote is False and valid(packet.get("id")))
    require(set(packet) == {"id", "packet", "sig"})
    put(mailbox, "inbox", packet, True)
