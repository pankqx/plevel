"""The map: cards, branches, layout and what the model gets to see.

    QT_QPA_PLATFORM=offscreen python tests/test_map.py
"""

import json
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
from plevel.arrangement import SHAPES, Arrangement, paint_all  # noqa: E402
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


def many_cards():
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
    return build(rows)


def test_nothing_overlaps():
    """In every shape, with cards of every size, folded or not."""
    for shape in SHAPES:
        for sizes in (lambda i: (CARD_W, 90 + 37 * (i % 7)), lambda i: (200 + 97 * (i % 6), 64 + 61 * (i % 11))):
            roots = many_cards()
            for i, node in enumerate(x for r in roots for x in (r, *r.everything())):
                node.w, node.h = sizes(i)
            for folded in (set(), {roots[0].parts[1].key}, {roots[0].key}):
                seen = arrange(roots, folded, shape)
                hidden = {c.key for r in roots for n in (r, *r.everything()) if n.key in folded for c in n.everything()}
                assert {n.key for n in seen} == {n.key for r in roots for n in (r, *r.everything())} - hidden
                for i, a in enumerate(seen):
                    for b in seen[i + 1:]:
                        assert a.x + a.w <= b.x or b.x + b.w <= a.x or a.y + a.h <= b.y or b.y + b.h <= a.y, (shape, a.title, b.title)
    columns = arrange(many_cards())
    assert all(abs(n.x - n.col * (CARD_W + GAP_X)) < 1 for n in columns)
    sides = arrange(many_cards(), shape="sides")
    top = sides[0]
    assert {n.x > top.x for n in top.grown()} == {True, False}, "branches on both sides"


def test_a_very_long_chat():
    rows = []
    for i in range(1500):
        rows += [msg(2 * i + 1, "user", f"q{i}", 2 * i), msg(2 * i + 2, "assistant", "a", 2 * i + 1)]
    roots = build(rows)
    assert len(roots[0].everything()) == 1499
    for shape in SHAPES:
        assert len(arrange(roots, set(), shape)) == 1500


def test_arrangement():
    a = Arrangement({"offsets": {"q1": [5, 6]}, "folded": ["q2"]})
    assert a.shape == "columns" and a.offsets == {"q1": [5.0, 6.0]} and a.folded == {"q2"}, "maps from before are kept"
    a.remember()
    a.shape = "tree"
    assert a.offsets == {}, "every shape has its own places"
    a.look("q1", name="Pumps", ink="sky", deep=True)
    a.size("q1", 5000, 10)
    assert a.looks["q1"] == {"name": "Pumps", "ink": "sky", "deep": True, "w": 820, "h": 64}
    key = a.add_note("mine", 10, 20)
    assert a.link("q1", key) and a.linked(key) == ["q1"]
    b = Arrangement(json.loads(json.dumps(a.saved())))
    assert b.saved() == a.saved()
    assert not a.link(key, "q1") and a.linked(key) == [], "the same again takes it away"
    assert a.undo() and a.shape == "columns" and not a.looks and not a.notes
    assert not a.undo() and a.redo() and a.looks and not a.redo()
    a.forget(["q1", key])
    assert not a.looks and not a.notes
    for odd in ({"shape": "spiral"}, {"looks": None, "links": [["a", "a"]]}, {"moved": {"x": {}}}):
        assert Arrangement(odd).shape == "columns" and not Arrangement(odd).links


def test_colours_go_down_a_branch():
    top, *_ = many_cards()
    kids = top.grown()
    state = Arrangement()
    paint_all([top], state)
    assert not any(n.ink for n in (top, *top.everything()))
    state.look(kids[1].key, ink="plum", deep=True)
    state.look(kids[1].everything()[0].key, ink="sky")
    paint_all([top], state)
    assert kids[1].ink == "plum" and kids[1].everything()[0].ink == "sky" and kids[1].everything()[1].ink == "plum" and not kids[0].ink
    state.paint = "branch"
    paint_all([top], state)
    assert not top.ink and kids[0].ink != kids[2].ink and kids[1].ink == "plum" and all(c.ink == kids[0].ink for c in kids[0].everything())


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
    win.map.grab_cards(card, alone=False)
    win.map.drag(QPointF(50, 30))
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


def write_words(editor, text):
    editor.setPlainText(text)
    editor.finish()


def check_customising(app, win):
    m = win.map
    win.new_chat()
    ask(app, win, "Solar pumps for a farm")
    top = m.selected
    ask(app, win, "Which size?")
    size = m.selected
    m.pick(top)
    ask(app, win, "Which brand?")
    brand = m.selected
    assert not m.name.isVisible(), "the first question is already the headline"
    m._auto = False
    m._look(300, 300, 1.0)

    # a name for a card, by double-clicking its headline; Esc leaves it as it was
    card = m.cards[size]
    at = m.mapFromScene(card.mapToScene(QPointF(60, 26)))
    QTest.mouseDClick(m.viewport(), Qt.LeftButton, pos=at)
    assert m.editor and m.editor.toPlainText() == "Which size?"
    QTest.keyClicks(m.editor, "The size")
    QTest.keyClick(m.editor, Qt.Key_Return)
    assert m.nodes[size].title == "The size" and "The size" in titles(win) and not m.editor
    m.edit_name(size)
    QTest.keyClicks(m.editor, "nonsense")
    QTest.keyClick(m.editor, Qt.Key_Escape)
    assert m.nodes[size].title == "The size"
    assert "Which size?" in str(win.rows), "the question itself stays"

    # a name for the map
    m.edit_map_name()
    write_words(m.editor, "Water for the farm")
    assert win.title_label.text() == "Water for the farm" and m.name.isVisible() and m.name.text == "Water for the farm"

    # size: take the corner and pull
    w, h = card.w, card.h
    m._look(card._to.x() + 200, card._to.y() + 100, 1.0)
    grip = m.mapFromScene(card.mapToScene(card.grip().center()))
    QTest.mousePress(m.viewport(), Qt.LeftButton, pos=grip)
    for step in (20, 60, 100):
        QTest.mouseMove(m.viewport(), grip + QPoint(step, step))
    QTest.mouseRelease(m.viewport(), Qt.LeftButton, pos=grip + QPoint(100, 100))
    assert abs(card.w - w - 100) < 3 and abs(card.h - h - 100) < 3, (w, card.w, h, card.h)
    assert m.nodes[brand].x > m.nodes[size].x + card.w, "the next column makes room"
    m.resize_cards(card, 230, 64)
    assert card.cut and card.w == 230, "a small card says Read on"
    m.usual_size(size)
    assert card.w == w and card.h == h

    # colour: one card, then the whole branch
    m.colour(size, "sky", deep=False)
    card.hover = 0.0
    assert card.node.ink == "sky" and theme.ink("sky")[0].lower() == card.fill().name() and not m.nodes[brand].ink
    m.colour(top, "honey", deep=True)
    assert {m.nodes[k].ink for k in (top, size, brand)} == {"honey"}
    m.restyle("paint", "branch")
    menu = m.ink_menu(m.nodes[top])
    assert menu.actions()[1].isChecked() and menu.actions()[1].isVisible()
    menu.close()

    # everything can be taken back, also with the cursor in the message box
    win.activateWindow()                    # earlier dialogs took the focus
    assert wait(app, win.isActiveWindow)
    win.input.setFocus()
    QTest.keyClick(win.input, Qt.Key_Z, Qt.ControlModifier)
    assert m.state.paint == "one"
    m.undo()
    assert m.nodes[size].ink == "sky" and not m.nodes[top].ink
    m.redo()
    assert m.nodes[size].ink == "honey"
    win.input.setPlainText("some text")
    QTest.keyClicks(win.input, "x")
    QTest.keyClick(win.input, Qt.Key_Z, Qt.ControlModifier)
    assert m.nodes[size].ink == "honey", "while there is text to take back, Ctrl+Z is for the text"
    win.input.clear()

    # dragging: the branch follows, unless Alt is held; near another card it lines up
    m._look(400, 300, 1.0)
    was = {k: QPointF(m.cards[k]._to) for k in (top, size, brand)}
    m.grab_cards(m.cards[top], alone=True)
    m.drag(QPointF(0, -90))
    m.dropped()
    assert m.cards[top]._to == was[top] + QPointF(0, -90) and m.cards[size]._to == was[size] and m.cards[brand]._to == was[brand]
    m._look(400, 300, 0.8)
    m.grab_cards(m.cards[size], alone=False)
    m.drag(QPointF(5, 57))
    assert m.cards[size]._to.x() == m.cards[top]._to.x() == was[size].x() and m.guides, "five pixels off: it snaps to the edge of the card above"
    m.drag(QPointF(57, 57))
    assert m.cards[size]._to.x() == was[size].x() + 57, "further away it goes where the hand goes"
    m.dropped()
    assert not m.guides
    m.undo()
    assert m.cards[size]._to == was[size]
    m.pick(size)
    m.toggle(top)
    m.toggle(brand)
    m.toggle(top)
    assert m.many == {size, brand}, "the chosen card counts, and choosing twice lets go"
    before = {k: QPointF(m.cards[k]._to) for k in (size, brand)}
    m.grab_cards(m.cards[size], alone=False)
    m.drag(QPointF(400, 777))
    m.dropped()
    steps = [m.cards[k]._to - before[k] for k in (size, brand)]
    assert steps[0] == steps[1] and steps[0].y() > 700, "chosen together, moved together"
    assert m.cancel() and not m.many and not m.cancel()

    # every shape, and the shape is remembered for the next new map
    for shape in SHAPES:
        m.restyle("shape", shape)
        assert wait(app, lambda: all(c.pos() == c._to for c in m.cards.values()), 3)
        for g in ("dots", "plain", "grain"):
            m.restyle("ground", g)
            assert not m.grab().isNull()
    cid, look = win.chat_id, m.state.saved()
    win.new_chat()
    assert m.state.shape == "sides" and not m.state.looks and not m.state.notes
    win.open_chat(cid)
    assert m.state.saved() == look and m.name.isVisible() and m.nodes[size].title == "The size"
    m.restyle("shape", "columns")
    return top, size, brand


def check_notes(app, win, top, size, brand):
    m = win.map
    m.write_note(QPointF(900, 700))
    write_words(m.editor, "The well is 80 m deep.\n\n- brother wants 5 HP")
    note = m.state.notes[0]["key"]
    assert m.nodes[note].body.startswith("The well") and m.cards[note]._to == QPointF(900, 700)
    # a question about a note: the model sees the note, and the card grows from it
    m.pick(note)
    assert "From your note “The well is 80 m deep" in win.from_label.text(), win.from_label.text()
    ask(app, win, "Is 3 HP enough?")
    told = sent()
    assert [r for r, _ in told] == ["assistant", "user"] and "80 m deep" in told[0][1] and told[1][1] == "Is 3 HP enough?"
    grown = m.selected
    assert m.nodes[grown].above.key == note and note in m.path_keys()
    # what grew from a note follows it
    was = m.cards[grown]._to
    m.grab_cards(m.cards[note], alone=False)
    m.drag(QPointF(0, 400))
    m.dropped()
    assert m.cards[grown]._to.y() - was.y() == m.cards[note]._to.y() - 700 != 0
    # connect two cards: a question from one also sees the other
    m.start_link(size)
    click(win, note)
    assert m.state.links == [[size, note]] and len(m.links) == 1 and not m.joining
    m.pick(size)
    assert "and 1 connected card" in win.from_label.text()
    ask(app, win, "So which one?")
    told = sent()
    assert "80 m deep" in told[-2][1] and told[-2][0] == "assistant" and told[-1] == ("user", "So which one?")
    ask(app, win, "And then?")
    assert str(sent()).count("80 m deep") == 1, "said once, not again with every question"
    # nothing of it may become a web search
    told = win._history()
    assert not any("80 m" in t for r, t in told if r == "user")
    # still there after opening the chat again
    cid = win.chat_id
    win.new_chat()
    win.open_chat(cid)
    assert m.state.links == [[size, note]] and m.nodes[grown].above.key == note
    # removing the note keeps the question that was asked about it; and it can come back
    m.drop_note(note)
    assert note not in m.nodes and m.nodes[grown].above is None and not m.links
    m.undo()
    assert m.nodes[grown].above.key == note and len(m.links) == 1
    # an empty note is no note
    n = len(m.state.notes)
    m.write_note()
    m.editor.finish()
    assert len(m.state.notes) == n and not m.editor
    # a map can live on notes alone
    for key in [k for k, x in list(m.nodes.items()) if not x.above and not x.meta.get("note")]:
        if key in m.nodes:
            answer("Delete")
            win.delete_card(m.nodes[key])
    assert win.body.currentWidget() is win.split
    pic = m.picture()
    assert pic.width() > 200


def check_following(app, win):
    """The branch follows the hand a little later, and everything stops moving when it has arrived."""
    m = win.map
    win.new_chat()
    ask(app, win, "first")
    top = m.selected
    ask(app, win, "second")
    ask(app, win, "third")
    child, last = m.nodes[top].flow.key, m.selected
    motion.set_reduced(False)
    was = {k: QPointF(m.cards[k].pos()) for k in (top, child, last)}
    m.grab_cards(m.cards[top], alone=False)
    m.drag(QPointF(300, 40))
    assert m.cards[top].pos() == was[top] + QPointF(300, 40), "the card is under the hand"
    assert m._wind.isActive() and m.cards[child].pos().x() < was[child].x() + 150
    wait(app, lambda: False, 0.06)
    assert m.cards[child].pos().x() > m.cards[last].pos().x() + 5, "the further away, the later"
    m.dropped()
    assert wait(app, lambda: not m._wind.isActive(), 3) and not m.loose
    assert all(m.cards[k].pos() - was[k] == QPointF(300, 40) for k in was)
    # the whole map in one look leaves the buttons in the corner free
    for shape in ("tree", "sides", "columns"):
        m.restyle("shape", shape)
        m.fit()
        x, y, z = m._cam_to
        for n in m.order:
            c = m.cards[n.key]
            right = (c._to.x() + c.w - x) * z + m.viewport().width() / 2
            foot = (c._to.y() + c.h - y) * z + m.viewport().height() / 2
            assert right <= m.bar.x() or foot <= m.bar.y() or (c._to.y() - y) * z + m.viewport().height() / 2 >= m.bar.geometry().bottom(), (shape, n.title)
    # a note is never buried by a change of shape or by a new card
    m.write_note(m.cards[last]._to + QPointF(20, 0))
    write_words(m.editor, "do not lose me")
    note = m.state.notes[0]["key"]
    def buried():
        a = m.cards[note]
        return [n.title for n in m.order if n.key != note and
                a._to.x() < m.cards[n.key]._to.x() + n.w and m.cards[n.key]._to.x() < a._to.x() + a.w and
                a._to.y() < m.cards[n.key]._to.y() + n.h and m.cards[n.key]._to.y() < a._to.y() + a.h]
    for shape in ("tree", "sides", "columns"):
        m.restyle("shape", shape)
        assert not buried(), (shape, buried())
    m.pick(last)
    at = m.cards[last]._to + QPointF(10, m.cards[last].h + 40)
    m.state.note(note).update(x=at.x(), y=at.y())
    ask(app, win, "fourth")
    assert not buried(), buried()
    where = win.db.get_chat(win.chat_id)["layout"]
    assert str(m.state.note(note)["x"]) in str(where), "the new place is kept"
    m.state.note(note).update(x=m.cards[top]._to.x() + 30, y=m.cards[top]._to.y() + 30)      # laid on a card by hand
    m.relayout()
    was = dict(m.state.note(note))
    m.pick(last)
    ask(app, win, "fifth")
    assert m.state.note(note) == was, "what was put there on purpose stays there"
    motion.set_reduced(True)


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
    top, size, brand = check_customising(app, win)
    print("ok customising")
    check_notes(app, win, top, size, brand)
    print("ok notes and connections")
    check_following(app, win)
    print("ok following")
    check_failure(app, win)
    print("ok failure")
    check_impatience(app, win)
    print("ok impatience")
    win.close()
    server.shutdown()
    print("ALL OK")


if __name__ == "__main__":
    main()
