"""The map: cards, branches, layout and what the model gets to see.

    QT_QPA_PLATFORM=offscreen python tests/test_map.py
"""

import os
import sqlite3
import tempfile
import time
from pathlib import Path

import sandbox  # noqa: E402,F401  (first: it points everything at throwaway folders)
import fake_ollama  # noqa: E402

server, port = fake_ollama.start(delay=0.001)
os.environ["OLLAMA_HOST"] = f"http://127.0.0.1:{port}"

from PySide6.QtCore import QPoint, QPointF, Qt, QTimer  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QPushButton  # noqa: E402

from plevel import main_window, motion, theme  # noqa: E402
from plevel.db import Database  # noqa: E402
from plevel.main_window import MainWindow  # noqa: E402
from plevel.tree import CARD_W, GAP_X, arrange, build, section_text, split_sections, title_of  # noqa: E402

Fake = fake_ollama.Handler
TMP = Path(tempfile.mkdtemp())
LONG = "It starts here.\n\n" + "\n\n".join(f"## Part {i}\n\n" + f"words about {i} " * 20 for i in (1, 2, 3))


# ------------------------------------------------------------ without a window
def msg(i, role, text, parent, **meta):
    return {"id": i, "role": role, "content": text, "parent": parent, "meta": meta}


def test_sections():
    intro, parts = split_sections(LONG)
    assert intro == "It starts here." and [t for t, _ in parts] == ["Part 1", "Part 2", "Part 3"]
    assert split_sections("## A\n\nshort\n\n## B\n\nshort")[1] == [], "a short answer stays on one card"
    assert len(split_sections("## A\n\nshort\n\n## B\n\nshort", always=True)[1]) == 2
    code = "```md\n## not one\n## nor this\n```\n" + "x " * 600
    assert split_sections(code) == (code, []), "headings inside code are code"
    assert split_sections("## Only one\n\n" + "x " * 600)[1] == []
    mixed = "# Title\n\nHello.\n\n## A **bold** one\n\na\n\n### deeper\n\nb\n\n## B\n\nc"
    intro, parts = split_sections(mixed, always=True)
    assert intro == "Hello." and parts[0][0] == "A bold one" and "### deeper" in parts[0][1] and len(parts) == 2
    assert section_text(LONG, "Part 2").startswith("Part 2\n\nwords about 2") and "about 1" not in section_text(LONG, "Part 2")
    assert section_text("no headings", "gone") == "no headings"
    assert title_of("Fix this\n\n```python\nx\n```") == "Fix this" and title_of("a " * 200).endswith("…")


def test_branches():
    rows = [msg(1, "user", "Pumps?", 0), msg(2, "assistant", LONG, 1), msg(3, "user", "next", 2), msg(4, "assistant", "ok", 3),
            msg(5, "user", "aside", 2), msg(6, "assistant", "ok", 5), msg(7, "user", "about two", 2, section="Part 2"),
            msg(8, "user", "unrelated", 0)]
    roots = build(rows)
    assert [r.title for r in roots] == ["Pumps?", "unrelated"]
    top = roots[0]
    assert top.flow.title == "next" and [s.title for s in top.sides] == ["aside"] and len(top.parts) == 3
    assert [s.title for s in top.parts[1].sides] == ["about two"] and top.parts[1].sides[0].above.section == "Part 2"
    # a card for a heading that is gone hangs on the answer itself
    rows[6]["meta"]["section"] = "renamed"
    assert [s.title for s in build(rows)[0].sides] == ["aside", "about two"]
    # a question without an answer still carries what came after it
    assert build([msg(1, "user", "a", 0), msg(2, "user", "b", 1)])[0].flow.title == "b"


def test_nothing_overlaps():
    rows, n = [], 0
    def add(role, text, parent, **meta):
        nonlocal n
        n += 1
        rows.append(msg(n, role, text, parent, **meta))
        return n
    for _ in range(2):
        a = add("assistant", LONG, add("user", "root", 0))
        for s in ("Part 1", "Part 2", "Part 2", "Part 3"):
            b = add("assistant", LONG, add("user", f"about {s}", a, section=s))
            add("assistant", "ok", add("user", "more", b))
            add("assistant", "ok", add("user", "beside", b))
    roots = build(rows)
    for i, node in enumerate(x for r in roots for x in (r, *r.everything())):
        node.h = 90 + 37 * (i % 7)
    seen = arrange(roots)
    boxes = [(c.col * (CARD_W + GAP_X), c.y, c.h, c.title) for c in seen]
    for i, (x, y, h, t) in enumerate(boxes):
        for x2, y2, h2, t2 in boxes[i + 1:]:
            assert x != x2 or y + h <= y2 or y2 + h2 <= y, (t, t2)
    top = roots[0]
    top_only = arrange(roots, {top.key})
    assert top.folded and len(top_only) == len(seen) - len(top.everything())


def test_old_chats_become_a_line():
    path = TMP / "old.db"
    old = sqlite3.connect(path)
    old.executescript("CREATE TABLE chats (id INTEGER PRIMARY KEY, title TEXT, model TEXT, system_prompt TEXT, created REAL, updated REAL);"
                      "CREATE TABLE messages (id INTEGER PRIMARY KEY, chat_id INTEGER, role TEXT, content TEXT, created REAL);"
                      "INSERT INTO chats VALUES (1,'a','m','',1,1),(2,'b','m','',1,1);")
    for i, (chat, role) in enumerate([(1, "user"), (2, "user"), (1, "assistant"), (2, "assistant"), (1, "user"), (1, "assistant")], 1):
        old.execute("INSERT INTO messages VALUES (?,?,?,?,1)", (i, chat, role, f"m{i}"))
    old.commit()
    old.close()
    for _ in range(2):                                      # opening it again changes nothing
        db = Database(path)
        assert [(m["id"], m["parent"]) for m in db.get_tree(1)] == [(1, 0), (3, 1), (5, 3), (6, 5)]
        root, = build(db.get_tree(1))
        assert root.flow.title == "m5" and not root.sides
        db.close()


def test_delete_branch():
    db = Database(TMP / "b.db")
    c = db.create_chat()
    a = db.add_message(c, "assistant", "a", parent=db.add_message(c, "user", "q", parent=0))
    b = db.add_message(c, "assistant", "b", parent=db.add_message(c, "user", "q2", parent=a))
    side = db.add_message(c, "user", "side", parent=a)
    db.delete_branch(b - 1)
    assert [m["id"] for m in db.get_tree(c)] == [a - 1, a, side]
    db.save_layout(c, {"at": a})
    assert db.get_layout(c) == {"at": a} and db.get_layout(999) == {}
    db.close()


# --------------------------------------------------------------- in the window
def wait(app, cond, timeout=10.0):
    end = time.time() + timeout
    while time.time() < end:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.01)
    return False


def answer(button: str):
    def act():
        d = QApplication.activeModalWidget()
        if d is None:
            QTimer.singleShot(20, act)
        else:
            next(b for b in d.findChildren(QPushButton) if button in b.text()).click()
    QTimer.singleShot(20, act)


def ask(app, win, text):
    n = len(win.rows)
    win.input.setPlainText(text)
    win.send()
    assert wait(app, lambda: not win._busy() and len(win.rows) >= n + 2), (text, win.ollama_error)
    wait(app, lambda: False, 0.05)


def sent():
    return [(m["role"], m["content"]) for m in Fake.last_chat["messages"] if m["role"] != "system"]


def click(win, key, spot=None):
    """A real click, in the middle of the headline unless told otherwise."""
    card = win.map.cards[key]
    QTest.mouseClick(win.map.viewport(), Qt.LeftButton, pos=win.map.mapFromScene(card.mapToScene(spot or QPointF(60, 26))))


def titles(win):
    return [n.title for n in win.map.order]


def check_growing(app, win):
    ask(app, win, "What is a pump?")
    first = win.map.selected
    assert titles(win) == ["What is a pump?"] and win.map.cards[first].node.answer_id
    assert win.map.cards[first].isVisible() and "From “What is a pump?”" in win.from_label.text()
    ask(app, win, "And a turbine?")
    second = win.map.selected
    assert win.map.nodes[first].flow.key == second and len(sent()) == 3
    # click the first card and ask again: a branch, and the model doesn't hear about the turbine
    click(win, first)
    assert win.map.selected == first and len(win.messages) == 2
    ask(app, win, "Who invented it?")
    assert "turbine" not in str(sent()) and [r for r, _ in sent()] == ["user", "assistant", "user"]
    side = win.map.selected
    assert [s.key for s in win.map.nodes[first].sides] == [side] and win.map.nodes[side].col == 1
    assert win.map.stems[side].on_path is False or first in win.map.path_keys()
    # one click under the card
    win.about_btns[0].click()
    assert wait(app, lambda: not win._busy() and len(win.rows) == 8)
    assert sent()[-1][1].startswith(main_window.ABOUT["deeper"]) and "Who invented it?" in sent()[2][1]
    # a click on the ground starts something new on the same map
    r = win.map.content_rect()
    win.map._look(r.center().x(), r.bottom() + 200, 1.0)
    QTest.mouseClick(win.map.viewport(), Qt.LeftButton, pos=QPoint(200, win.map.viewport().height() // 2 + 60))
    assert win.map.selected == "" and "new stem" in win.from_label.text(), win.from_label.text()
    ask(app, win, "Something else")
    assert len(sent()) == 1 and win.map.nodes[win.map.selected].above is None
    return first, second, side


def check_memory(app, win, first, second, side):
    # fold, drag and the open card are still there after opening the chat again
    win.map.pick(second)
    assert "turbine" in str(win.messages)
    card = win.map.cards[side]
    was, child = card.pos(), win.map.cards[win.map.nodes[side].flow.key]
    child_was = child.pos()
    win.map.drag(card, QPointF(50, 30))
    win.map.dropped()
    assert card.pos() - was == QPointF(50, 30) == child.pos() - child_was, "what grew from a card moves with it"
    win.map.fold(side)
    assert not child.isVisible() and win.map.nodes[side].folded
    cid = win.chat_id
    win.new_chat()
    assert not win.map.cards and win.body.currentWidget() is win.welcome and not win.view_switch.isVisible()
    win.open_chat(cid)
    assert win.map.selected == second and win.map.nodes[side].folded and win.map.cards[side].pos() == was + QPointF(50, 30)
    win.map.fold(side)
    win.map.tidy()
    assert wait(app, lambda: win.map.cards[side].pos() == was, 2)
    # walking with the keyboard
    win.map.pick(first)
    QTest.keyClick(win.map, Qt.Key_Down)
    assert win.map.selected == second
    QTest.keyClick(win.map, Qt.Key_Up)
    QTest.keyClick(win.map, Qt.Key_Right)
    assert win.map.selected == side


def check_try_again(app, win, first):
    # an answer that nothing grew from is replaced; one with branches is kept, with a new one beside it
    win.map.pick(first)
    before = titles(win)
    win.regenerate()
    assert wait(app, lambda: not win._busy() and len(win.map.order) == len(before) + 1)
    assert titles(win).count("What is a pump?") == 2
    n = len(win.rows)
    win.regenerate()
    assert wait(app, lambda: not win._busy() and len(win.rows) == n)
    # and it can be deleted again, with everything that grew from it
    here = win.map.nodes[win.map.selected]
    answer("Cancel")
    win.delete_card(here)
    assert len(win.rows) == n
    answer("Delete")
    win.delete_card(here)
    assert len(win.rows) == n - 2 and here.key not in win.map.cards
    answer("Delete")
    win.delete_card(win.map.nodes[first])
    assert titles(win) == ["Something else"] and not win.map.nodes.get(first)


def check_explore(app, win):
    win.new_chat()
    win.set_make("map")
    assert win.make_btn.text() == "Explore"
    states = set()
    win._render_timer.timeout.connect(lambda: states.update((n.title, n.state) for n in win.map.order))
    fake_delay, Fake.delay = Fake.delay, 0.02
    ask(app, win, "Solar pumps")
    Fake.delay = fake_delay
    assert ("Costs", "wait") in states and ("Costs", "run") in states, states
    top = win.map.nodes[win.map.selected]
    assert [p.title for p in top.parts] == ["Why now", "Costs", "Next steps"] and len(win.rows) == 2
    # a question about one card sends that card, not the whole answer
    click(win, top.parts[1].key)
    assert win.section == "Costs" and "From “Costs”" in win.from_label.text()
    ask(app, win, "Too expensive?")
    told = sent()[1][1]
    assert told.startswith("Costs") and "Why now" not in told and "Next steps" not in told
    assert win.map.nodes[win.map.selected].above.title == "Costs"
    ask(app, win, "and used ones?")
    assert sent()[1][1] == told, "later questions on that branch keep the same short memory"


def check_views(app, win):
    for view, m, c in (("thread", False, True), ("both", True, True), ("map", True, False)):
        win.set_view(view)
        app.processEvents()
        assert (win.map.isVisible(), win.chat.isVisible()) == (m, c), view
    win.map._auto = False
    win.map.fit()
    assert wait(app, lambda: win.map._cam.value == 1.0, 3)
    r = win.map.mapFromScene(win.map.content_rect()).boundingRect()
    assert win.map.viewport().rect().contains(r), "fit shows everything"
    for z in (0.12, 0.3, 0.5, 0.8, 1.6):                   # every level of detail draws
        win.map._look(0, 0, z)
        assert not win.map.grab().isNull()
    pic = win.map.picture()
    assert pic.width() > CARD_W and win.map.selected
    old = main_window.QFileDialog.getSaveFileName
    main_window.QFileDialog.getSaveFileName = lambda *a: (str(TMP / "map"), "")
    win.export_map()
    main_window.QFileDialog.getSaveFileName = old
    assert (TMP / "map.png").stat().st_size > 5000
    # opening a card reads it at full size beside the map
    win.map.opened.emit(win.map.nodes[win.map.selected])
    assert win.view == "both" and win.chat.isVisible()
    win.set_view("map")


def check_impatience(app, win):
    """Pressing Enter again and again must neither send twice nor end the program."""
    win.new_chat()
    for i in range(12):
        n = len(win.rows)
        win.input.setPlainText(f"quick {i}")
        win.send_or_stop()
        sent_once = len(win.rows)
        assert sent_once == n + 1 and win._busy()
        app.processEvents()
        while win.streaming_text is not None and win.prepare_worker.isRunning():
            time.sleep(0.0005)
        assert win._busy(), 'between "ready" and "sent" it is still working'
        win.regenerate()
        assert len(win.rows) == sent_once
        if i % 2:
            win.send_or_stop()                          # Stop in the middle of it
        assert wait(app, lambda: not win._busy())
    assert wait(app, lambda: win.send_btn.isEnabled())


def check_failure(app, win):
    win.new_chat()
    Fake.fail = {"qwen2.5-coder:1.5b", "qwen2.5-coder:7b"}
    win.input.setPlainText("will fail")
    win.send()
    assert wait(app, lambda: not win._busy() and win.ollama_error)
    assert win.error_bar.isVisible() and titles(win) == ["will fail"]
    Fake.fail = set()
    ask(app, win, "try once more")
    assert not win.error_bar.isVisible() and titles(win) == ["will fail", "try once more"]


def main():
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
    app = QApplication([])
    theme.load_fonts()
    theme.install(app, "light")
    motion.set_reduced(True) if hasattr(motion, "set_reduced") else None
    win = MainWindow(Database(TMP / "t.db"))
    win.show()
    assert wait(app, lambda: win.model_combo.count() == 2)
    first, second, side = check_growing(app, win)
    print("ok growing")
    check_memory(app, win, first, second, side)
    print("ok memory")
    check_try_again(app, win, first)
    print("ok try again and delete")
    check_explore(app, win)
    print("ok explore")
    check_views(app, win)
    print("ok views")
    check_failure(app, win)
    print("ok failure")
    check_impatience(app, win)
    print("ok impatience")
    win.close()
    server.shutdown()
    print("ALL OK")


if __name__ == "__main__":
    main()
