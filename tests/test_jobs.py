"""Several models, long documents and the web:  QT_QPA_PLATFORM=offscreen python tests/test_jobs.py

A fake Ollama and a tiny local website stand in for the real ones.
"""

import os
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["XDG_CONFIG_HOME"] = tempfile.mkdtemp()
os.environ["PLEVEL_DEEP_HOST"] = "off"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import fake_ollama  # noqa: E402

server, port = fake_ollama.start(delay=0)
HOST = os.environ["OLLAMA_HOST"] = f"http://127.0.0.1:{port}"

from plevel import jobs, ollama_client as oc, web  # noqa: E402
from plevel.context import Project, est_tokens  # noqa: E402
from plevel.documents import Document  # noqa: E402
from plevel.jobs import Board, Job, Runner  # noqa: E402

Fake = fake_ollama.Handler
SMALL, BIG = "qwen2.5-coder:1.5b", "qwen2.5-coder:7b"
OUT = Path(tempfile.mkdtemp())


def models():
    return {m.name: m for m in oc.installed(HOST)}


def go(question="What is a pump?", **kw):
    """Run one job. Returns (answer, meta, streamed text, requests the models got)."""
    Fake.log.clear()
    streamed = []
    job = Job(question=question, lead=kw.pop("lead", BIG), models=models(), out_dir=OUT, **kw)
    r = Runner(job, HOST, Board(), streamed.append)
    text, meta = r.run()
    return text, meta, "".join(streamed), list(Fake.log)


def user(request) -> str:
    return request["messages"][-1]["content"]


def test_models_are_described():
    found = models()
    assert list(found) == [SMALL, BIG], "embedding models can't chat, so they are left out"
    assert found[BIG].coder and found[BIG].params == "7.6B" and not found[BIG].custom
    assert not oc.can_chat("bge-m3") and oc.can_chat("qwen3.5:4b") and oc.can_chat("llama3.2:3b")
    assert not oc.ModelInfo("qwen3.5:4b").coder and oc.ModelInfo("deepseek-coder-v2").coder
    assert oc.clean_name(" My Helper! ") == "my-helper" and oc.clean_name("a/b:v1") == "a/b:v1"


def test_make_edit_delete_model():
    oc.create_model(HOST, "helper", SMALL, "Answer in one line.", {"temperature": 0.4, "num_ctx": 4096}, ("hi", "hello"))
    info = oc.describe(models()["helper:latest"], HOST)
    assert info.custom and info.parent == SMALL and info.system == "Answer in one line."
    assert info.options == {"temperature": 0.4, "num_ctx": 4096} and info.example == ("hi", "hello")
    # one built from a GGUF file has no base to edit, but keeps its instructions
    Fake.models["mine:latest"] = {**Fake.models[SMALL], "parent": "/usr/share/ollama/blobs/sha256-abc", "system": "I am Mine."}
    mine = oc.describe(models()["mine:latest"], HOST)
    assert mine.system == "I am Mine." and not mine.custom
    del Fake.models["mine:latest"]
    plain = oc.describe(models()[SMALL], HOST)
    assert plain.system == "", "the stock sentence of a downloaded model is not used"
    # its own instructions and settings win; the chat's are added only if you wrote them
    assert jobs.instructions(info, "Standard.", False) == "Answer in one line."
    assert jobs.instructions(info, "Mine.", True) == "Answer in one line.\n\nMine."
    assert jobs.instructions(plain, "Standard.", False) == "Standard."
    all_ = {**models(), info.name: info}
    Fake.log.clear()
    Runner(Job(question="hi", lead=info.name, models=all_), HOST).run()
    assert Fake.log[0]["options"]["num_ctx"] == 4096 and Fake.log[0]["messages"][0]["content"].startswith("Answer in one line.")
    oc.delete_model(HOST, "helper:latest")
    assert "helper:latest" not in models()
    seen = []
    oc.pull_model(HOST, "tiny", lambda text, share: seen.append(share))
    assert "tiny:latest" in models() and seen[-2] == 1.0
    oc.delete_model(HOST, "tiny:latest")
    for bad in (lambda: oc.pull_model(HOST, "nope"), lambda: oc.create_model(HOST, "x", "missing", "", {}),
                lambda: oc.delete_model(HOST, "missing")):
        try:
            bad()
        except oc.ModelError as exc:
            assert "exist" in str(exc) or "not found" in str(exc)
        else:
            raise AssertionError("an error from Ollama must be reported")


def test_stop_works_before_the_first_word():
    Fake.hang = 5
    try:
        call = oc.Call(BIG, [{"role": "user", "content": "hi"}], host=HOST)
        threading.Timer(0.3, call.cancel).start()
        t = time.time()
        assert call.text() == "" and time.time() - t < 1.5, "Stop must not wait for the model"
        r = Runner(Job(question="hi", lead=BIG, team=[SMALL, BIG], mode="compare"), HOST)
        threading.Timer(0.3, r.stop).start()
        t = time.time()
        try:
            r.run()
        except oc.Stopped:
            assert time.time() - t < 1.5
        else:
            raise AssertionError("a stopped job must say so")
    finally:
        Fake.hang = 0


def test_compare():
    Fake.mode, Fake.fixes = "names", []
    text, meta, streamed, log = go(mode="compare", team=[BIG, SMALL])
    assert [r["model"] for r in log] == [SMALL, BIG, BIG], "the lead goes last, so it stays loaded"
    assert log[0]["keep_alive"] == 0 and "keep_alive" not in log[1], "make room before the bigger model loads"
    judged = user(log[2])
    assert "ANSWER A" in judged and "ANSWER B" in judged and judged.count(SMALL) == 1, \
        "names appear only inside the fake answers themselves"
    assert text in (f"Answer from {SMALL}.", f"Answer from {BIG}.") and streamed == text
    assert meta["by"].startswith("Written by") and len(meta["steps"]) == 3
    assert all(s["state"] == "done" for s in meta["steps"])
    # with something to fix, the lead writes a corrected answer
    Fake.fixes = ["The price is missing."]
    text, meta, _, log = go(mode="compare", team=[BIG, SMALL])
    assert len(log) == 4 and "The price is missing." in user(log[3]) and "corrected by" in meta["by"]
    assert '"best": "A" or "B"' in user(log[2]), "the shape of the answer is also said in words"
    Fake.no_think_option = True
    assert go(mode="compare", team=[BIG, SMALL])[0], "a server without the think option still works"
    Fake.no_think_option = False
    # one model running out of memory must not lose the other answer
    Fake.fail, Fake.fixes = {BIG}, []
    text, meta, _, _ = go(mode="compare", team=[BIG, SMALL])
    assert text == f"Answer from {SMALL}." and meta["steps"][1]["state"] == "fail"
    assert "system memory" in meta["steps"][1]["note"]
    Fake.fail = {BIG, SMALL}
    try:
        go(mode="compare", team=[BIG, SMALL])
    except oc.ModelError as exc:
        assert "system memory" in str(exc)
    else:
        raise AssertionError("no answers at all is an error")
    Fake.fail = set()


def test_team():
    Fake.mode = "names"
    text, meta, streamed, log = go("Write a pump calculator and explain the price", mode="team", team=[BIG, SMALL])
    kinds = [s["kind"] for s in meta["steps"]]
    assert kinds == ["plan", "work", "work", "judge"], kinds
    assert {s["model"] for s in meta["steps"][1:3]} == {BIG, SMALL}, "everybody gets a part"
    final = user(log[-1])
    assert "PART 1" in final and "PART 2" in final and "Part 2 forgets the price." in final
    assert log[-1]["model"] == BIG and "Put together by" in meta["by"] and text == streamed
    # the same model's parts run back to back
    order = [r["model"] for r in log[1:-2]]
    assert order == sorted(order), order
    # a question that can't be split is answered by everyone instead
    Fake.parts, before = [{"task": "Answer it", "skill": "facts"}], Fake.parts
    _, meta, _, _ = go(mode="team", team=[BIG, SMALL])
    assert [s["kind"] for s in meta["steps"]] == ["plan", "work", "work", "judge"] and "everyone" in meta["steps"][0]["note"]
    Fake.parts = before


def test_who_does_what():
    m = {"q4": oc.ModelInfo("qwen3.5:4b", 3_400_000_000), "c7": oc.ModelInfo("qwen2.5-coder:7b", 4_700_000_000),
         "c1": oc.ModelInfo("qwen2.5-coder:1.5b", 986_000_000)}
    r = Runner(Job(question="", lead="q4", models=m), HOST)
    who = r.assign(["code", "writing", "facts"], ["c7", "c1", "q4"])
    assert who[0] == "c7" and who[1] == "q4" and len(set(who)) == 3, who


def test_sloppy_json():
    Fake.mode, Fake.loose = "names", True
    try:
        text, meta, _, log = go(mode="compare", team=[BIG, SMALL])
        b = user(log[2]).split("ANSWER B\n")[1].split("\nEND OF")[0]
        assert text == b and len(log) == 3, "'Answer B' means B, and a fix called 'none' is no fix"
        _, meta, _, _ = go(mode="team", team=[BIG, SMALL])
        assert [s["kind"] for s in meta["steps"]] == ["plan", "work", "work", "judge"]
        text, meta, _, _ = go("Wind mills", make="slides", mode="team", team=[BIG, SMALL])
        assert text.startswith("# Wind mills") and "## Costs" in text and meta["file"]
    finally:
        Fake.loose = False


def test_files():
    Fake.mode = ""
    text, meta, _, log = go("Solar pumps for farms", make="word")
    f = Path(meta["file"]["path"])
    assert f.exists() and f.name == "Solar pumps.docx" and text.startswith("# Solar pumps") and len(log) == 1
    _, meta, _, _ = go("Solar pumps for farms", make="slides")
    assert Path(meta["file"]["path"]).name == "Solar pumps.pptx"
    # a team writes one section each
    text, meta, streamed, log = go("Solar pumps for farms", make="word", mode="team", team=[BIG, SMALL])
    assert text.count("\n## ") == 3 and "Heading again" not in text and streamed == text
    assert Path(meta["file"]["path"]).name == "Solar pumps 2.docx", "never overwrite an earlier file"
    assert SMALL in text and BIG in text and meta["by"].startswith("Written by")
    text, meta, _, _ = go("Solar pumps", make="slides", mode="team", team=[BIG, SMALL])
    assert text.startswith("# Solar pumps\n\nFor small farms\n\n## Why now\n- point by"), text


def long_document(pages=30) -> Document:
    body = [f"Section {i}. " + "The farm keeps records of water and fuel. " * 60 for i in range(1, pages + 1)]
    body[16] += " The warranty lasts 7 years and covers the motor."
    return Document("manual.pdf", body, kind="page")


def test_documents():
    Fake.mode = "names"
    short = Document("note.txt", ["The code word is mango."])
    _, _, _, log = go("What is the code word?", docs=[short])
    assert "The code word is mango." in user(log[0]) and user(log[0]).endswith("What is the code word?")
    doc = long_document()
    # one fact: only the matching passages are sent, with their page
    _, meta, _, log = go("How long is the warranty on the motor?", docs=[doc])
    assert len(log) == 1 and "[manual.pdf, page 17]" in user(log[0]) and "7 years" in user(log[0])
    # the whole thing: every part is read, then the notes are used
    _, meta, _, log = go("Summarise this document", docs=[doc])
    parts = [r for r in log if "This is part of a longer document" in user(r)]
    assert len(parts) >= 5 and "Section 30." in user(parts[-1]) and "NOTES taken while reading" in user(log[-1])
    assert meta["steps"][0]["kind"] == "read" and "page" in meta["steps"][0]["text"]
    for r in log:
        size = sum(est_tokens(m["content"]) for m in r["messages"])
        assert size + r["options"]["num_predict"] * 0.6 < 8192, f"{size} tokens don't fit the window"
    for q, whole in (("What does the contract say about rent?", False), ("explain this pdf", True), ("summarise your last answer", False),
                     ("Who signed it?", False), ("what is this about", True), ("key points please", True)):
        assert jobs.wants_whole(q) is whole, q


def test_everything_fits_a_small_window():
    Fake.mode, Fake.fixes = "names", ["Add the price."]
    proj = Path(tempfile.mkdtemp())
    for i in range(30):
        (proj / f"mod{i}.py").write_text(f"def pump_{i}(water):\n" + "    water += 1  # pump\n" * 60)
    past = [("user", "tell me about pumps " * 200), ("assistant", "pumps move water " * 300)] * 3
    for mode in ("solo", "compare", "team"):
        *_, log = go("Explain the pump warranty " + "please " * 100, mode=mode, team=[BIG, SMALL], docs=[long_document()],
                     project=Project(proj), history=past, num_ctx=4096)
        for r in log:
            size = sum(est_tokens(m["content"]) for m in r["messages"])
            assert size < 4096 * 0.95, f"{mode}: {size} tokens"


# ------------------------------------------------------------- the web
class Site(BaseHTTPRequestHandler):
    seen: list[str] = []

    def log_message(self, *a):
        pass

    def do_GET(self):
        Site.seen.append(self.path)
        if self.path == "/moved":
            self.send_response(302)
            self.send_header("Location", "http://192.168.1.1/admin")
            self.end_headers()
            return
        if self.path == "/blocked":
            self.send_response(403)
            self.end_headers()
            return
        n = self.path.strip("/")
        html = (f"<html><head><title>Page {n}</title></head><body><nav>Home Login Cart</nav><article><h1>Pumps {n}</h1>"
                f"<p>The subsidy for page {n} is {n}000 rupees, paid within ninety days of the visit by the inspector.</p>"
                "<pre>x = 1\n  y = 2</pre></article><footer>Cookie policy</footer></body></html>").encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(html)


def test_web():
    site = ThreadingHTTPServer(("127.0.0.1", 0), Site)
    threading.Thread(target=site.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{site.server_address[1]}"
    for u in (base + "/1", "http://192.168.1.1/", "http://[::1]/", "file:///etc/passwd", "ftp://example.com/x"):
        try:
            web.fetch(u)
        except web.WebError:
            pass
        else:
            raise AssertionError(f"{u} must be refused")
    assert not Site.seen, "a refused address must not even be contacted"

    # from here on, pretend our little site is on the internet
    real_check, real_search, real_fetch = web.check_public, web.search, web.fetch
    web.check_public = lambda u: None if u.startswith(base) else real_check(u)
    asked = []
    web.search = lambda q, count=6: asked.append(q) or [web.Page(f"Result {n}", f"{base}/{n}", f"snippet {n}", False)
                                                        for n in ("1", "blocked", "2")]
    try:
        page = web.fetch(base + "/1")
        assert page.title == "Page 1" and "1000 rupees" in page.text and "Login" not in page.text and "Cookie" not in page.text
        assert "x = 1\n  y = 2" in page.text, "code keeps its indentation"
        for bad, words in (("/moved", "own network"), ("/blocked", "refuses")):
            try:
                web.fetch(base + bad)
            except web.WebError as exc:
                assert words in str(exc), exc
            else:
                raise AssertionError(bad)

        Fake.mode = "names"
        _, meta, _, log = go("What is the pump subsidy?", web=True)
        assert asked == ["What is the pump subsidy"], "a short question is its own search"
        sent = user(log[-1])
        assert "SOURCE [1]" in sent and "1000 rupees" in sent and "snippet blocked" in sent, "a refused page keeps its snippet"
        assert [s["url"] for s in meta["sources"]] == [f"{base}/1", f"{base}/2", f"{base}/blocked"]
        assert "Today is" in log[-1]["messages"][0]["content"] and "like [1]" in log[-1]["messages"][0]["content"]
        # a follow-up is turned into search words, made only from what the user typed
        doc = Document("secret.txt", ["The password is mango."])
        go("and this year?", web=True, history=[("user", "pump subsidy"), ("assistant", "PRIVATE ANSWER")], docs=[doc])
        first = user(Fake.log[0])
        assert asked[-1] == "solar pump subsidy 2026" and "pump subsidy" in first
        assert "PRIVATE" not in first and "mango" not in first, "only your own words may shape the search"
        # an address in the question is opened, not searched for
        n = len(asked)
        _, meta, _, log = go(f"Summarise {base}/7", web=True)
        assert len(asked) == n and "7000 rupees" in user(log[-1])

        def broken(q, count=6):
            raise web.WebError("Couldn't search the web.")
        web.search = broken
        _, meta, _, log = go("What is new?", web=True)
        assert meta["steps"][0]["state"] == "fail" and "from memory" in log[-1]["messages"][0]["content"]
        # with the switch off nothing goes online, whatever the question says
        web.search = web.fetch = None
        go(f"open {base}/9 and search the web", web=False)
    finally:
        web.check_public, web.search, web.fetch = real_check, real_search, real_fetch


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
    print("ALL OK")
