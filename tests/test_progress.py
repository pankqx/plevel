"""The percentage and the time left:  python tests/test_progress.py"""

import json
import tempfile
import time
from pathlib import Path

import sandbox  # noqa: E402,F401  (first: it points everything at throwaway folders)

from plevel.progress import Pace, Progress, left_text  # noqa: E402


def test_goes_up_and_never_back():
    p = Progress(Pace())
    a = p.start("answer", "small", read=350, write=110)     # 6 s loading, 1 s reading, 10 s writing
    t0, seen = a.started, []
    for s in (0.1, 2, 5, 7, 30):
        seen.append(p.percent(t0 + s))
    assert seen == sorted(seen) and 0 < seen[0] < 3 and 30 < seen[3] < 45, seen
    assert seen[4] < 45, "no first word yet: it waits below the point where writing starts"
    for _ in range(55):
        p.word(a)
    half = p.percent(t0 + 30)
    assert 60 < half < 80, half
    for _ in range(500):                                    # far more words than expected
        p.word(a)
    assert half < p.percent(t0 + 40) < 99.5
    p.finish(a)
    assert p.percent(t0 + 40) == 99, "100 is for when the answer is really there"


def test_more_work_turns_up():
    p = Progress(Pace())
    plan = p.start("plan", seconds=4)
    p.finish(plan)
    before = p.percent()
    assert before == 99
    p = Progress(Pace())
    p.expect("plan", seconds=4)
    p.expect("write", "m", read=100, write=200)
    p.finish(p.start("plan"))
    before = p.percent()
    for i in range(4):
        p.expect(f"part{i}", "m", read=100, write=400)
    after = p.percent()
    assert before <= after < before + 1, (before, after)
    last = after
    for key in ("write", "part0", "part1", "part2", "part3"):
        p.finish(p.start(key, "m"))
        assert p.percent() > last
        last = p.percent()
    assert last == 99


def test_dropped_work_is_not_finished_work():
    p = Progress(Pace())
    p.expect("draft", "m", read=100, write=300)
    p.expect("draft2", "m", read=100, write=300)
    p.finish(p.start("draft", "m"))
    now = p.percent()
    p.drop("draft2")
    assert abs(p.percent() - now) < 1.5, "taking work off the list does not jump the bar"
    assert p.seconds_left() == 0


def test_learns():
    path = Path(tempfile.mkdtemp()) / "sub" / "pace.json"
    pace = Pace(path)
    guess = pace.of("m")["write"]
    pace.learn("m", {"load": 3.0, "read": 1.0, "read_tokens": 900, "write": 10.0, "write_tokens": 50}, "answer")
    assert pace.of("m") == {"load": 3.0, "read": 900.0, "write": 5.0} != guess
    pace.learn("m", {"load": 0.05, "read": 0.0, "read_tokens": 5, "write": 10.0, "write_tokens": 100}, "answer")
    assert pace.of("m")["load"] == 3.0, "already in memory says nothing about loading"
    assert 5 < pace.of("m")["write"] < 10
    assert pace.usual("answer", 0) == 65.0 and pace.usual("other", 7) == 7
    again = Pace(path)
    assert again.of("m") == pace.of("m") and again.usual("answer", 0) == 65.0
    for broken in ("", "[]", '{"models": 3}', json.dumps({"models": {}})):
        path.write_text(broken)
        assert Pace(path).of("m") == Pace.START
    # a second question to the same model doesn't count loading again
    pace = Pace()
    pace.last = "m"
    warm = Progress(pace).expect("a", "m", write=10).wait
    cold = Progress(pace).expect("a", "other", write=10).wait
    assert warm < 1 < cold


def test_waking():
    p = Progress(Pace())
    i = p.start("a", "big", read=10, write=50)
    assert p.waking() == "big"
    p.word(i)
    assert p.waking() == ""


def test_work_that_counts_itself():
    p = Progress(Pace())
    i = p.start("web", seconds=6)
    i.share = 0.5
    assert 48 < p.percent(time.time()) < 60


def test_words():
    assert left_text(2) == "nearly done" and left_text(22) == "about 20 s left" and left_text(70) == "about a minute left"
    assert left_text(200) == "about 3 minutes left"


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
    print("ALL OK")
