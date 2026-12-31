import json
import pytest
import pp_ops, pp_adapters, automatic, secure, storage


def test_dense_tail(tmp_path, device_store):
    db = storage.Store.create(tmp_path / "test.db")
    try:
        rows = [dict(task="공통 검색") for _ in range(4001)] + [dict(task="공통 검색 끝")]
        db.put_history(dict(data=[dict(name="x", list=rows)]))
        assert db.search("공통 검색 끝")[0]["idx"] == 4001
        assert len(db.search("공통", 5000)) == 4002
        assert db.search("공통", 2) == db._scan_history(db.d["history"]["data"], lambda m: True, 2)
    finally:
        db.close()


def test_safe(monkeypatch, capsys):
    monkeypatch.setattr(pp_ops, "ENABLED", True)
    pp_ops.emit("secret", "ok", 1)
    pp_ops.emit("pump", "secret", 1)
    pp_ops.emit("pump", "ok", "secret")

    @pp_ops.measured("verify")
    def fail(self):
        raise ConnectionError("secret")

    with pytest.raises(ConnectionError):
        fail(None)
    event = json.loads(capsys.readouterr().err)
    assert set(event) == {"op", "code", "us"}
    assert event["code"] == "offline"


def test_extensions():
    uid = secure.new_id()
    assert pp_adapters.respond(pp_adapters.MockBackend(), uid, "질문") == "접수 완료"
    mailbox = pp_adapters.MemoryMailbox()
    packet = dict(id=uid, packet={})
    automatic.put(mailbox, "inbox", packet, False)
    automatic.put(mailbox, "inbox", packet, True)
    with pytest.raises(ValueError, match="CONFLICT"):
        automatic.put(mailbox, "inbox", dict(id=uid, packet={"x": 1}), True)
    assert mailbox.read("inbox", uid) == packet


def test_doctor(monkeypatch):
    monkeypatch.setattr(pp_ops.sqlite3, "connect", lambda *_: 1 / 0)
    assert pp_ops.doctor() == 1


def test_reindex_on_target_removal(tmp_path, device_store):
    db = storage.Store.create(tmp_path / "test.db")
    try:
        row = dict(task="base", targets=[dict(reply="needle"), dict(reply="other")])
        history = dict(data=[dict(name="room", list=[row])])
        db.put_history(history)
        assert db.search("needle")
        row["targets"].clear()
        db.put_history(history)
        assert not db.search("needle")
        assert not db._target_snap
        assert not db.conn.execute("SELECT count(*) FROM target").fetchone()[0]
        history["data"][0]["list"].clear()
        db.put_history(history)
        assert not db.search("base")
    finally:
        db.close()


def test_delivery(tmp_path, device_store):
    a = secure.Vault(tmp_path / "a", new="Owner")
    b = secure.Vault(tmp_path / "b", new="Peer")
    a.trust(b.public())
    b.trust(a.public())
    uid = secure.new_id()
    packet = secure.envelope(a, "Peer", uid, "질문")
    box = pp_adapters.MemoryMailbox()
    pp_adapters.deliver(box, packet)
    pp_adapters.deliver(box, packet)
    assert secure.unpack(b, box.read("inbox", uid), uid, "Owner") == "질문"


def test_queue(monkeypatch, capsys):
    from types import SimpleNamespace as NS

    monkeypatch.setattr(pp_ops, "ENABLED", True)

    @pp_ops.measured("pump")
    def poll(self):
        pass

    poll(NS(v=NS(d={"sent": {"secret": {"stage": "post"}, "done": {"stage": None}}})))
    event = json.loads(capsys.readouterr().err)
    assert event["queued"] == 1 and "secret" not in str(event)
