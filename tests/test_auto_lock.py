"""
tests/test_auto_lock.py

publish-due is check-then-write; the exclusive lock makes "once per ET day" real under
concurrent runs. Fakes only (no WordPress): exactly one apply when two runs race.
"""

import asyncio
import json
import os
import threading
import time

import pytest

from blog_engine.core import auto_collect, auto_lock, auto_run, release
from tests.release_support import NOW, FakePublic, FakeWP, w  # noqa: F401
from tests.test_auto_publish_due import draft, meta_for


@pytest.fixture
def raced(w, tmp_path):
    w.auto = tmp_path / "auto"
    release.switch_on(str(w.data))
    auto_run.switch_on(w.auto)
    w.release("auto-a-1", meta_for("a-1"))
    draft(w, "auto-a-1", NOW - __import__("datetime").timedelta(days=1))
    return w


def test_two_concurrent_runs_apply_exactly_once(raced):
    w = raced
    calls, barrier = [], threading.Barrier(2)

    async def slow_publish(pid, apply=False, **kw):
        calls.append(apply)
        if not apply:
            await asyncio.sleep(0.4)        # both runs are inside the check-then-write window
        return [f"published: {pid}"] if apply else ["dry"]

    def one(out, i):
        barrier.wait()
        out[i] = asyncio.run(auto_run.publish_due(
            releases_repo=str(w.repo), state_dir=str(w.state), data_dir=str(w.data),
            auto_dir=w.auto, wp=FakeWP(FakePublic()), public=FakePublic(), now=NOW,
            publish=slow_publish))

    out = [None, None]
    ts = [threading.Thread(target=one, args=(out, i)) for i in (0, 1)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert calls.count(True) == 1
    assert sum("holds the lock" in o[0] for o in out) == 1
    assert [e["event"] for e in auto_collect.read_ledger(w.auto)].count("publish_due") == 1
    assert not (w.auto / auto_lock.LOCK_FILE).exists()


def test_intent_is_written_before_the_apply(raced):
    w = raced
    seen = []

    async def pub(pid, apply=False, **kw):
        if apply:
            seen.append([e["event"] for e in auto_collect.read_ledger(w.auto)])
            raise RuntimeError("crash mid-apply")
        return ["dry"]

    with pytest.raises(RuntimeError):
        asyncio.run(auto_run.publish_due(
            releases_repo=str(w.repo), state_dir=str(w.state), data_dir=str(w.data),
            auto_dir=w.auto, wp=None, public=None, now=NOW, publish=pub))
    assert seen[-1].count("publish_due") == 1
    assert not (w.auto / auto_lock.LOCK_FILE).exists()      # released even on a crash


def write_lock(auto, pid, nonce="old"):
    auto.mkdir(parents=True, exist_ok=True)
    (auto / auto_lock.LOCK_FILE).write_text(json.dumps({"pid": pid, "start": 1, "nonce": nonce}))


def test_live_lock_blocks_and_stale_lock_is_reclaimed(tmp_path):
    auto = tmp_path / "auto"
    write_lock(auto, os.getpid())
    with pytest.raises(auto_lock.LockBusy):
        auto_lock.acquire(auto)
    write_lock(auto, 2 ** 22 + 12345)       # a pid that is not running
    with auto_lock.exclusive(auto):
        held = json.loads((auto / auto_lock.LOCK_FILE).read_text())
        assert held["pid"] == os.getpid() and held["nonce"] != "old"
    assert list(auto.iterdir()) == []       # lock and the stale grave are both gone


def test_stale_reclaim_race_has_one_winner(tmp_path):
    auto = tmp_path / "auto"
    write_lock(auto, 2 ** 22 + 12345)
    wins, barrier = [], threading.Barrier(4)

    def go():
        barrier.wait()
        try:
            auto_lock.acquire(auto)
            wins.append(1)
        except auto_lock.LockBusy:
            pass

    ts = [threading.Thread(target=go) for _ in range(4)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert wins == [1]


def test_unreadable_lock_is_trusted_until_old(tmp_path):
    auto = tmp_path / "auto"
    auto.mkdir()
    p = auto / auto_lock.LOCK_FILE
    p.write_text("")
    with pytest.raises(auto_lock.LockBusy):
        auto_lock.acquire(auto)
    old = time.time() - 3600
    os.utime(p, (old, old))
    auto_lock.release(auto, auto_lock.acquire(auto))
