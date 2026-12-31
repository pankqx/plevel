"""The window, used like a person would:  QT_QPA_PLATFORM=offscreen python tests/test_workflow.py

Rename and delete chats, attach documents, make files, let models work together, edit models.
"""

import os
import tempfile
import time
from pathlib import Path

import sandbox  # noqa: E402,F401  (first: it points everything at throwaway folders)
import fake_ollama  # noqa: E402

server, port = fake_ollama.start(delay=0.001)
os.environ["OLLAMA_HOST"] = f"http://127.0.0.1:{port}"

from PySide6.QtCore import QMimeData, QPointF, Qt, QTimer, QUrl  # noqa: E402
from PySide6.QtGui import QDropEvent  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QInputDialog, QLineEdit, QMenu, QPushButton  # noqa: E402

from plevel import export, main_window, theme  # noqa: E402
from plevel.db import Database  # noqa: E402
from plevel.main_window import MainWindow  # noqa: E402

Fake = fake_ollama.Handler
SMALL, BIG = "qwen2.5-coder:1.5b", "qwen2.5-coder:7b"
TMP = Path(tempfile.mkdtemp())


def wait(app, cond, timeout=10.0):
    end = time.time() + timeout
    while time.time() < end:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.01)
    return False


def answer(button: str = "", text: str = ""):
    """Answer the dialog that is about to open."""
    def act():
        d = QApplication.activeModalWidget()
        if d is None:
            QTimer.singleShot(20, act)
            return
        if isinstance(d, QInputDialog):
            d.findChild(QLineEdit).setText(text)
            d.accept()
        else:
            next(b for b in d.findChildren(QPushButton) if button in b.text()).click()
    QTimer.singleShot(20, act)


def ask(app, win, text, count):
    win.input.setPlainText(text)
    win.send()
    assert wait(app, lambda: win.streaming_text is None and len(win.messages) == count and not win.worker.isRunning()), \
        (text, win.ollama_error, len(win.messages))


def titles(win):
    return [win.chat_list.item(i).text() for i in range(win.chat_list.count())
            if win.chat_list.item(i).data(Qt.UserRole) is not None]


def check_chats(app, win):
    for t in ("first question", "second question", "third question"):
        win.new_chat()
        ask(app, win, t, 2)
    assert titles(win) == ["third question", "second question", "first question"]

    # the three dots at the end of a row open a menu, and don't open the chat
    lst = win.chat_list
    row = next(i for i in range(lst.count()) if lst.item(i).text() == "first question")
    here = win.chat_id
    QTest.mouseClick(lst.viewport(), Qt.LeftButton, pos=lst.dots_rect(lst.item(row)).center())
    menu = next(m for m in lst.findChildren(QMenu) if m.isVisible())
    assert [a.text().split("\t")[0] for a in menu.actions()] == ["Rename", "Delete"] and win.chat_id == here
    answer(text="Pump maths")
    menu.actions()[0].trigger()
    assert titles(win) == ["third question", "second question", "Pump maths"], "renaming must not reorder the list"

    # a click elsewhere on the row opens it; the header can rename and delete it
    r = lst.visualItemRect(lst.item(row))
    QTest.mouseClick(lst.viewport(), Qt.LeftButton, pos=r.center())
    assert win.title_label.text() == "Pump maths" and win.rename_btn.isVisible()
    answer(text="Better name")
    win.rename_btn.click()
    assert win.title_label.text() == "Better name"
    answer("Cancel")
    win.delete_btn.click()
    assert "Better name" in titles(win), "Cancel keeps the chat"
    cid = win.chat_id
    answer("Delete")
    win.delete_btn.click()
    assert titles(win) == ["third question", "second question"] and win.chat_id is None and not win.delete_btn.isVisible()
    assert win.db.get_messages(cid) == [], "its messages must be gone too"

    # Delete on the keyboard, from the list
    lst.setFocus()
    lst.setCurrentRow(next(i for i in range(lst.count()) if lst.item(i).text() == "second question"))
    answer("Delete")
    QTest.keyClick(lst, Qt.Key_Delete)
    assert titles(win) == ["third question"]


def check_documents(app, win):
    pdf, code = TMP / "report.pdf", TMP / "calc.py"
    export.save("pdf", "# Report\n\nThe budget is 4500 rupees.", pdf)
    code.write_text("print('hi')\n")
    win.new_chat()
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(pdf)), QUrl.fromLocalFile(str(code))])
    win.dropEvent(QDropEvent(QPointF(5, 5), Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier))
    assert win.attachments == [code] and win.reading, "code goes in the message, the PDF is read as a document"
    win.input.setPlainText("What is the budget?")
    win.send()                                          # pressed while it is still being read
    assert not win.messages and win.waiting_to_send
    assert wait(app, lambda: len(win.messages) == 2 and win.streaming_text is None), "it sends itself afterwards"
    sent = Fake.last_chat["messages"][-1]["content"]
    assert "4500 rupees" in sent and "calc.py" in sent
    assert "4500" not in win.messages[0][1] and win.extras[0]["files"] == ["report.pdf"]
    # the document stays with the chat, also after opening it again
    cid = win.chat_id
    win.new_chat()
    assert not win.docs
    win.open_chat(cid)
    assert [d.name for d in win.docs] == ["report.pdf"] and win.docs[0].kind == "page"
    ask(app, win, "And who approved it?", 4)
    assert "4500 rupees" in Fake.last_chat["messages"][-1]["content"]
    win.remove_document(0)
    assert not win.docs and not win.db.get_documents(cid)
    # one click on Summarise
    win.new_chat()
    win.attach_paths([pdf])
    assert wait(app, lambda: win.docs and not win.reading)
    win._doc_action("summary")
    assert wait(app, lambda: len(win.messages) == 2 and win.streaming_text is None)
    assert win.title_label.text() == "report.pdf"
    # a file that can't be read says why, and nothing else breaks
    (TMP / "old.doc").write_bytes(b"\xd0\xcf")
    answer("OK")
    win.attach_paths([TMP / "old.doc"])
    assert wait(app, lambda: not win.reading and not win.read_worker.isRunning())


def check_making_files(app, win):
    win.new_chat()
    win.set_make("word")
    assert win.make_btn.text() == "Word"
    ask(app, win, "Solar pumps", 2)
    f = Path(win.extras[1]["file"]["path"])
    assert f.exists() and f.suffix == ".docx" and f.parent.name == "Plevel"
    card = win.chat.items[1][2].file_card
    assert card.name.text() == f.name
    on_map = win.map.cards[win.map.selected]            # on the map it is one click on the card
    opened = []
    win.map.open_file = opened.append
    spot = win.map.mapFromScene(on_map.mapToScene(on_map.file_box().center()))
    QTest.mouseClick(win.map.viewport(), Qt.LeftButton, pos=spot)
    assert opened == [f], opened
    win.set_view("thread")
    assert card.isVisibleTo(win)
    assert win.make == "chat", "one document, then back to normal answers"
    ask(app, win, "thanks", 4)
    assert "file" not in win.extras[3]
    # trying a document again makes a document again
    win.new_chat()
    win.set_make("slides")
    ask(app, win, "Solar pumps", 2)
    win.regenerate()
    assert wait(app, lambda: len(win.messages) == 2 and win.streaming_text is None and not win.worker.isRunning())
    assert win.extras[1]["file"]["path"].endswith(".pptx")
    # any answer can be saved in another format
    old = main_window.QFileDialog.getSaveFileName
    main_window.QFileDialog.getSaveFileName = lambda *a: (str(TMP / "saved"), "")
    try:
        for kind, ext in (("word", ".docx"), ("slides", ".pptx"), ("pdf", ".pdf"), ("markdown", ".md")):
            win.chat.items[1][2].save_requested.emit(kind, win.messages[1][1])
            assert wait(app, lambda: win.save_task.isFinished()) and (TMP / f"saved{ext}").exists(), kind
    finally:
        main_window.QFileDialog.getSaveFileName = old


def check_together(app, win):
    win.new_chat()
    win.set_mode("team")
    assert win.mode_btn.text() == "Team: 2 models" and not win.model_combo.isVisible()
    ask(app, win, "Write a calculator and explain the price", 2)
    steps = win.extras[1]["steps"]
    assert [s["kind"] for s in steps] == ["plan", "work", "work", "judge"]
    view = win.chat.items[1][2].steps
    assert view.isVisibleTo(win) and "2 models, 4 steps" in view.head.text() and not view.box.isVisible()
    view.head.click()
    view.rows[1][0].click()
    assert view.box.isVisible() and view.rows[1][1].isVisible(), "a step opens to show what was written"
    cid = win.chat_id
    win.new_chat()
    win.open_chat(cid)
    assert win.extras[1]["steps"] == steps, "how it was made is saved with the chat"
    win.set_theme("dark")
    assert win.chat.items[1][2].steps.steps == steps
    # stopping half-way keeps what is there and leaves the app usable
    win.new_chat()
    Fake.hang = 3
    win.input.setPlainText("Something long")
    win.send()
    assert wait(app, lambda: any(s["state"] == "run" for s in win.live_steps))
    t = time.time()
    win.send_or_stop()
    assert wait(app, lambda: not win.worker.isRunning() and win.streaming_text is None) and time.time() - t < 1.5
    Fake.hang = 0
    # an error is shown, and the next question works
    Fake.fail = {SMALL, BIG}
    win.input.setPlainText("again")
    win.send()
    assert wait(app, lambda: win.streaming_text is None and win.ollama_error)
    assert "system memory" in win.ollama_error
    Fake.fail = set()
    n = len(win.messages)
    win.set_mode("solo")
    ask(app, win, "one more", n + 2)
    assert Fake.last_chat["model"] == win.model_combo.currentText()


def check_models(app, win):
    win.activateWindow()                    # earlier dialogs took the focus
    assert wait(app, win.isActiveWindow)
    QTest.keyClick(win, Qt.Key_M, Qt.ControlModifier)
    s = win.studio
    assert win.pages.currentWidget() is s and win.title_label.text() == "Models"
    s.start_new(SMALL)
    assert s.name_edit.text() == "my-qwen2.5-coder"
    s.name_edit.setText("Pump Helper")
    s.system_edit.setPlainText("Answer in one line.")
    s.ask_edit.setText("price?")
    s.reply_edit.setPlainText("120000")
    s.temp.setValue(5)
    s.save()
    assert wait(app, lambda: "pump-helper:latest" in win.models), s.note.text()
    assert s.editing == "pump-helper:latest" and s.system_edit.toPlainText() == "Answer in one line."
    assert s.form_title.text() == "Edit pump-helper" and s.reply_edit.toPlainText() == "120000"
    # chat with it: its own instructions and temperature are used
    s.use_model.emit("pump-helper:latest")
    assert win.pages.currentWidget() is win.chat_page and win.model_combo.currentText() == "pump-helper:latest"
    ask(app, win, "price?", 2)
    assert Fake.last_chat["messages"][0]["content"].startswith("Answer in one line.") and Fake.last_chat["options"]["temperature"] == 0.5
    assert "expert programming assistant" not in Fake.last_chat["messages"][0]["content"]
    assert "own instructions, temperature 0.5" in win.own_note.text()
    # give it a new name and new instructions
    win.show_page(s)
    s.name_edit.setText("pumps")
    s.system_edit.setPlainText("Answer in two lines.")
    s.save()
    assert wait(app, lambda: "pumps:latest" in win.models and "pump-helper:latest" not in win.models), s.note.text()
    assert win.models["pumps:latest"].system == "Answer in two lines."
    # a downloaded model can't be overwritten by accident
    s.start_new(SMALL)
    s.name_edit.setText(BIG)
    s.save()
    assert "downloaded model" in s.note.text() and not win.models[BIG].custom
    # download and delete
    s.pull_edit.setText("ollama pull tiny")
    s.pull()
    assert wait(app, lambda: "tiny:latest" in win.models), s.pull_note.text()
    assert s._current_name() == "tiny:latest" and s.right.currentWidget() is s.about
    s.pull_edit.setText("nope")
    s.pull()
    assert wait(app, lambda: "does not exist" in s.pull_note.text()) and s.pull_btn.text() == "Get"
    for name in ("tiny:latest", "pumps:latest"):
        s._want = name
        s.set_models(win.models)
        answer("Delete")
        s.delete()
        assert wait(app, lambda: name not in win.models), name
    win.activateWindow()
    assert wait(app, win.isActiveWindow)
    QTest.keyClick(win, Qt.Key_Escape)
    assert win.pages.currentWidget() is win.chat_page


def main():
    app = QApplication([])
    theme.load_fonts()
    theme.install(app, "light")
    path = TMP / "t.db"
    win = MainWindow(Database(path))
    win.show()
    assert wait(app, lambda: win.model_combo.count() == 2)
    for check in (check_chats, check_documents, check_making_files, check_together, check_models):
        check(app, win)
        print("ok", check.__name__)
    n = win.chat_rows()
    win.close()

    # without Ollama the window is still complete and says what to do
    host, main_window.DEFAULT_HOST = main_window.DEFAULT_HOST, "http://127.0.0.1:1"
    win = MainWindow(Database(TMP / "alone.db"))
    win.resize(1360, 860)
    win.show()
    assert wait(app, lambda: win.ollama_error and "Can't reach Ollama" in win.ollama_error)
    assert wait(app, lambda: win.make_btn.text() == "Answer" and win.project_btn.text() == "Project: none", 2), \
        ("the buttons keep their words in a wide window", win.width(), win.composer.width(), win.make_btn.text(), win.project_btn.text())
    win.close()
    main_window.DEFAULT_HOST = host

    # a database from before this version still opens
    import sqlite3
    old = sqlite3.connect(TMP / "old.db")
    old.executescript("CREATE TABLE chats (id INTEGER PRIMARY KEY, title TEXT, model TEXT, system_prompt TEXT, created REAL, updated REAL);"
                      "CREATE TABLE messages (id INTEGER PRIMARY KEY, chat_id INTEGER, role TEXT, content TEXT, created REAL);"
                      "INSERT INTO chats VALUES (1,'old one','m','',1,1); INSERT INTO messages VALUES (1,1,'user','hello',1);")
    old.commit()
    old.close()
    win = MainWindow(Database(TMP / "old.db"))
    win.open_chat(1)
    assert win.messages == [("user", "hello")] and win.extras == {} and n > 0
    wait(app, lambda: win.model_combo.count() == 2)
    win.close()
    server.shutdown()
    print("ALL OK")


if __name__ == "__main__":
    main()
