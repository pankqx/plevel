"""Deep brain + skins:  QT_QPA_PLATFORM=offscreen python tests/test_deep.py

A fake llama-server stands in for the 35B deep brain; checks that it shows
up in the model list, streams replies, and that the OVERCLOCK skins build.
"""

import json
import os
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["XDG_CONFIG_HOME"] = tempfile.mkdtemp()
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import fake_ollama  # noqa: E402

server, port = fake_ollama.start(delay=0.001)
deep, deep_port = fake_ollama.start_deep()
os.environ["OLLAMA_HOST"] = f"http://127.0.0.1:{port}"
os.environ["PLEVEL_DEEP_HOST"] = f"http://127.0.0.1:{deep_port}"
os.environ.pop("PLEVEL_SKIN", None)

from PySide6.QtWidgets import QApplication  # noqa: E402

from plevel import ollama_client as oc  # noqa: E402
from plevel import theme  # noqa: E402


def wait(app, cond, timeout=10.0):
    end = time.time() + timeout
    while time.time() < end:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.01)
    return False


def main():
    app = QApplication([])

    # the deep brain is found and named
    assert oc.deep_model() == "Qwen3.6-35B-A3B-UD-IQ3_XXS", oc.deep_model()
    assert oc.deep_model("off") is None
    assert oc.deep_model("http://example.com:8090") is None, "non-local hosts must be refused"

    # it joins the model list after the Ollama models
    got = []
    w = oc.ModelListWorker(os.environ["OLLAMA_HOST"])
    w.done.connect(got.append)
    w.start()
    assert wait(app, lambda: got), "model list did not arrive"
    names = got[0]
    assert names[:2] == ["qwen2.5-coder:1.5b", "qwen2.5-coder:7b"], names
    assert names[-1] == oc.DEEP_PREFIX + "Qwen3.6-35B-A3B-UD-IQ3_XXS", names

    # chatting with it streams from /v1/chat/completions
    tokens, done = [], []
    cw = oc.ChatWorker(names[-1], [{"role": "user", "content": "lookup speed?"}], {"temperature": 0.3})
    cw.token.connect(tokens.append)
    cw.finished_ok.connect(done.append)
    cw.start()
    assert wait(app, lambda: done), "deep reply did not finish"
    assert done[0] == fake_ollama.DEEP_REPLY and len(tokens) > 1, (done, tokens)
    sent = fake_ollama.DeepHandler.last_chat
    assert sent["stream"] is True and sent["messages"][0]["content"] == "lookup speed?"
    assert sent["chat_template_kwargs"] == {"enable_thinking": False}

    # Ollama models still go to Ollama
    tokens2, done2 = [], []
    cw2 = oc.ChatWorker("qwen2.5-coder:1.5b", [{"role": "user", "content": "hi"}], {})
    cw2.finished_ok.connect(done2.append)
    cw2.start()
    assert wait(app, lambda: done2), "ollama reply did not finish"
    assert done2[0] == fake_ollama.REPLY

    # skins: every look builds a stylesheet, and the desktop's choice is followed
    for name in theme.SKINS:
        theme.apply_skin(name)
        css = theme.stylesheet()
        assert theme.ACCENT in css and "{" in css, name
    assert theme.detect_skin() == "classic", "no Roamsa settings → classic"
    cfg = Path(os.environ["XDG_CONFIG_HOME"]) / "roamsa"
    cfg.mkdir(parents=True)
    (cfg / "settings.json").write_text(json.dumps({"skin": "overclock", "neon": "toxic"}))
    assert theme.detect_skin() == "overclock-toxic"
    (cfg / "settings.json").write_text(json.dumps({"skin": "bauhaus", "neon": "toxic"}))
    assert theme.detect_skin() == "classic"
    os.environ["PLEVEL_SKIN"] = "overclock-crimson"
    assert theme.detect_skin() == "overclock-crimson"
    theme.apply_skin("overclock-ice")
    assert theme.NEON and theme.R_MD == 2 and theme.ACCENT == "#00E5FF"
    theme.apply_skin("classic")
    assert not theme.NEON and theme.R_MD == 12

    print("ALL OK")


if __name__ == "__main__":
    main()
