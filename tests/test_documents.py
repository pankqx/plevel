"""Reading and writing files:  QT_QPA_PLATFORM=offscreen python tests/test_documents.py

PDF, Word, PowerPoint and scans in; Word, PowerPoint and PDF out. No model needed.
"""

import os
import tempfile
from pathlib import Path

import sandbox  # noqa: E402,F401  (first: it points everything at throwaway folders)

import docx  # noqa: E402
import pptx  # noqa: E402
from PySide6.QtGui import QFont, QGuiApplication, QImage, QPainter, QPdfWriter  # noqa: E402

from plevel import export, theme  # noqa: E402
from plevel.documents import Document, DocumentError, has_ocr, read_document, tidy  # noqa: E402
from plevel.system import GET_OCR  # noqa: E402

TMP = Path(tempfile.mkdtemp())

DOC = """Sure! Here is your document:

# Solar pumps

A brief for the **Mangaluru** team, see [the page](https://mnre.gov.in) and `config.json`.

## Why now

1. Diesel costs rose 18%.
2. Pumps got cheaper.

## Plan

- Start with 40 farms
  - 25 coastal
- Measure

1. First visit
2. Install

| Item | Cost |
|---|---|
| Pump | 1,20,000 |

```python
def saved(litres):
    return litres
```
"""

DECK = """# Solar pumps
For the field team

## Slide 1: Why now
- Diesel is **expensive**
  - 18% in two years
Notes: Ask who paid for fuel.

## Costs
| Item | Cost |
|---|---|
| Pump | 1,20,000 |

## Risks
""" + "\n".join(f"- Risk number {i} explained in a line of text" for i in range(1, 11))


def fails(path) -> str:
    try:
        read_document(path)
    except DocumentError as exc:
        return str(exc)
    raise AssertionError(f"{path} should have been refused")


def make_pdf(path: Path, pages: list[str]):
    w = QPdfWriter(str(path))
    p = QPainter(w)
    p.setFont(QFont("Hanken Grotesk", 14))
    for i, text in enumerate(pages):
        if i:
            w.newPage()
        p.drawText(500, 500, 8000, 9000, 0, text)
    p.end()


def test_word_out_and_back():
    f = TMP / "a.docx"
    export.save("word", DOC, f)
    d = docx.Document(str(f))
    styles = [(p.style.name, p.text) for p in d.paragraphs if p.text]
    assert styles[0] == ("Title", "Solar pumps"), "the chatty first line must go, the title must be a Title"
    assert ("Heading 1", "Why now") in styles and ("List Bullet 2", "25 coastal") in styles
    firsts = [p._p.pPr.numPr.numId.val for p in d.paragraphs if p.text in ("Diesel costs rose 18%.", "First visit")]
    assert len(set(firsts)) == 2, "the second numbered list must start at 1 again"
    assert d.tables[0].cell(1, 1).text == "1,20,000"
    assert "    return litres" in next(t for _, t in styles if "def saved" in t), "code keeps its indentation"
    back = read_document(f)
    assert "# Why now" in back.text() and "Item | Cost" in back.text() and "the page" in back.text()


def test_slides_out_and_back():
    f = TMP / "a.pptx"
    n = export.to_pptx(DECK, f)
    slides = list(pptx.Presentation(str(f)).slides)
    titles = [s.shapes.title.text for s in slides]
    assert n == len(slides) and titles == ["Solar pumps", "Why now", "Costs", "Risks", "Risks (continued)"], titles
    assert slides[1].notes_slide.notes_text_frame.text == "Ask who paid for fuel."
    body = slides[1].placeholders[1].text_frame.paragraphs
    assert [(p.text, p.level) for p in body] == [("Diesel is expensive", 0), ("18% in two years", 1)]
    halves = [len(s.placeholders[1].text_frame.paragraphs) for s in slides[3:]]
    assert sum(halves) == 10 and abs(halves[0] - halves[1]) <= 1, halves
    back = read_document(f)
    assert back.kind == "slide" and len(back.pages) == 5 and "Speaker notes: Ask" in back.pages[1]
    for odd in ("**Slide 1: Intro**\n- a\n**Slide 2: More**\n- b", "### One\n- a\n### Two\n- b", "# A\n- x\n# B\n- y", "no outline"):
        assert export.to_pptx(odd, TMP / "odd.pptx") >= 2, odd
    assert export.parse_deck("").slides == []


def test_pdf_out_and_back():
    f = TMP / "a.pdf"
    export.save("pdf", DOC, f)
    d = read_document(f)
    assert d.kind == "page" and "Solar pumps" in d.pages[0] and "1,20,000" in d.text()


def test_pages_and_parts():
    f = TMP / "long.pdf"
    make_pdf(f, [f"Chapter {i}\n\nThe secret number of chapter {i} is {i * 111}." for i in range(1, 6)])
    seen = []
    d = read_document(f, lambda i, n: seen.append((i, n)))
    assert len(d.pages) == 5 and seen[-1] == (5, 5) and "333" in d.pages[2], d.pages
    assert next(c.start for c in d.chunks() if "444" in c.text) == 4, "a passage must know its page"
    big = Document("b.pdf", [f"Page {i} says. " + "words and words. " * 120 for i in range(1, 21)], kind="page")
    parts = big.parts(1500)
    assert 5 < len(parts) < 20 and parts[0][0].startswith("page") and "Page 20 says" in parts[-1][1]
    joined = "".join(t for _, t in parts)
    assert all(f"Page {i} says" in joined for i in range(1, 21)), "nothing may be lost between parts"
    assert max(len(t) for _, t in parts) / 3.5 < 1700


def test_scans():
    img = QImage(1600, 500, QImage.Format_RGB32)
    img.fill(0xFFFFFFFF)
    p = QPainter(img)
    p.setFont(QFont("Hanken Grotesk", 40))
    p.drawText(80, 200, "Invoice total 4521 rupees")
    p.end()
    pic, pdf = TMP / "scan.png", TMP / "scan.pdf"
    img.save(str(pic))
    w = QPdfWriter(str(pdf))
    p = QPainter(w)
    p.drawImage(p.viewport().adjusted(0, 0, 0, -p.viewport().height() * 3 // 4), img)
    p.end()
    if has_ocr():
        assert "4521" in read_document(pic).text()
        d = read_document(pdf)
        assert "4521" in d.text() and "OCR" in d.note
    else:
        print("   (tesseract is not installed, OCR itself not tested)")
    path, os.environ["PATH"] = os.environ["PATH"], ""
    try:
        assert GET_OCR in fails(pdf) and GET_OCR in fails(pic)
    finally:
        os.environ["PATH"] = path


def test_refusals():
    (TMP / "old.doc").write_bytes(b"\xd0\xcf\x11\xe0")
    (TMP / "bad.pdf").write_bytes(b"not a pdf")
    (TMP / "bad.docx").write_bytes(b"not a zip")
    (TMP / "x.bin").write_bytes(b"\0\1\2")
    (TMP / "empty.txt").write_text("  \n")
    assert "save it as .docx" in fails(TMP / "old.doc")
    for name in ("bad.pdf", "bad.docx", "x.bin", "empty.txt", "missing.pdf"):
        assert name in fails(TMP / name)


def test_small_things():
    assert tidy("infor-\nmation and\nmore\n\n\n\nNew  para") == "information and more\n\nNew para"
    assert export.file_name("A/B: what? (draft)") == "AB what draft"
    a = export.free_path(TMP, "Same", ".md")
    a.write_text("x")
    assert export.free_path(TMP, "Same", ".md").name == "Same 2.md"
    assert export.clean_document("```markdown\n# T\n\ntext\n```") == "# T\n\ntext"
    assert export.clean_document("Text first\n\n# Then a heading").startswith("Text first"), "only chat filler is cut"
    assert export.plain("**b** and `c` and [l](http://x) and snake_case_name") == "b and c and l and snake_case_name"


if __name__ == "__main__":
    app = QGuiApplication([])
    theme.load_fonts()
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
    print("ALL OK")
