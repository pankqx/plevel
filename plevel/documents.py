"""Reads documents into plain text: PDF, Word, PowerPoint, text files and pictures of text.

No model is involved, so the text is exact and even a long file takes seconds. A document is
kept as a list of pages, which is how answers can say "page 4".
"""

from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from .context import TEXT_EXTS, Chunk, est_tokens

PICTURES = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}
DOCUMENTS = {".pdf", ".docx", ".pptx"} | PICTURES
OLD_OFFICE = {".doc": ".docx", ".ppt": ".pptx", ".xls": ".csv", ".xlsx": ".csv", ".odt": ".docx", ".odp": ".pptx"}
FILTER = ("Documents, code and pictures of text (*.pdf *.docx *.pptx *.txt *.md *.csv *.png *.jpg *.jpeg "
          "*.webp *.py *.js *.ts *.java *.c *.cpp *.html *.css *.json *.sql *.sh);;All files (*)")

MAX_BYTES = 200_000_000
MAX_OCR_PAGES = 80
OCR_DPI = 200
PASSAGE_TOKENS = 260            # small enough to be about one thing, big enough to make sense


class DocumentError(Exception):
    """Said to the user as it is, so it explains what to do."""


@dataclass
class Document:
    name: str
    pages: list[str]
    path: str = ""
    kind: str = "text"          # what one "page" is called: page, slide or text
    note: str = ""
    id: int = 0                 # its row in the database, once saved
    _chunks: list[Chunk] = field(default_factory=list, repr=False)

    @property
    def words(self) -> int:
        return sum(len(p.split()) for p in self.pages)

    @property
    def tokens(self) -> int:
        return sum(est_tokens(p) for p in self.pages)

    def text(self) -> str:
        """Everything, with page marks when there is more than one page."""
        if len(self.pages) == 1:
            return self.pages[0]
        unit = self.kind if self.kind != "text" else "part"
        return "\n\n".join(f"[{unit} {i}]\n{p}" for i, p in enumerate(self.pages, 1) if p.strip())

    def summary(self) -> str:
        size = f"{self.words:,} words"
        return size if self.kind == "text" else f"{len(self.pages)} {self.kind}{'s' if len(self.pages) != 1 else ''}, {size}"

    def chunks(self) -> list[Chunk]:
        """Short passages for finding the relevant ones. `start` is the page number."""
        if not self._chunks:
            for number, page in enumerate(self.pages, 1):
                for body in _passages(page):
                    self._chunks.append(Chunk(self.name, number, number, body, body.lower(), est_tokens(body)))
        return self._chunks

    def parts(self, budget: int) -> list[tuple[str, str]]:
        """The whole document in as few pieces as fit `budget` tokens: (label, text)."""
        out: list[tuple[str, str]] = []
        first = last = 0
        buf: list[str] = []
        used = 0

        def flush():
            nonlocal buf, used
            if buf:
                unit = self.kind if self.kind != "text" else "part"
                label = f"{unit} {first}" if first == last else f"{unit}s {first} to {last}"
                out.append((label, "\n\n".join(buf)))
            buf, used = [], 0

        for c in self.chunks():
            if used + c.tokens > budget:
                flush()
            if not buf:
                first = c.start
            buf.append(c.text)
            last = c.start
            used += c.tokens
        flush()
        if self.kind == "text":
            out = [(f"part {i}", text) for i, (_, text) in enumerate(out, 1)]
        return out


def _passages(text: str) -> list[str]:
    """Split at paragraph ends, then sentence ends, so no passage stops in mid-thought."""
    limit = int(PASSAGE_TOKENS * 3.5)
    pieces: list[str] = []
    for para in re.split(r"\n\s*\n", text):
        para = para.strip()
        while len(para) > limit:
            cut = max(para.rfind(". ", 0, limit), para.rfind("\n", 0, limit))
            cut = cut + 1 if cut > limit // 3 else para.rfind(" ", 0, limit)
            cut = cut if cut > 0 else limit
            pieces.append(para[:cut].strip())
            para = para[cut:].strip()
        if para:
            pieces.append(para)
    out: list[str] = []
    for piece in pieces:                       # join small neighbours: headings stay with their text
        if out and len(out[-1]) + len(piece) + 2 <= limit:
            out[-1] += "\n\n" + piece
        else:
            out.append(piece)
    return out


def tidy(text: str) -> str:
    """Repair what PDF extraction breaks: split words, hard line ends, runs of spaces."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\u00ad", "").replace("\ufffe", "-")
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffd]", "", text)
    text = re.sub(r"(\w)-\n(?=[a-z])", r"\1", text)
    lines = [re.sub(r"[ \t\u00a0]+", " ", ln).strip() for ln in text.split("\n")]
    out: list[str] = []
    for ln in lines:
        # a line that starts in lower case continues the sentence above it
        if out and ln and out[-1] and ln[0].islower() and out[-1][-1] not in ".:;!?":
            out[-1] += " " + ln
        else:
            out.append(ln)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()


# ---------------------------------------------------------------- formats
def _pdf(path: Path, progress, stop) -> Document:
    from PySide6.QtPdf import QPdfDocument      # PDFium, already part of PySide6

    pdf = QPdfDocument()
    err = pdf.load(str(path))
    if err == QPdfDocument.Error.IncorrectPassword:
        raise DocumentError(f"{path.name} is locked with a password. Save an unlocked copy and attach that.")
    if err != QPdfDocument.Error.None_:
        raise DocumentError(f"{path.name} can't be read as a PDF. The file may be damaged.")
    try:
        n = pdf.pageCount()
        pages = []
        for i in range(n):
            if stop():
                raise DocumentError("Stopped reading.")
            pages.append(tidy(pdf.getAllText(i).text()))
            progress(i + 1, n)
        note = ""
        blank = [i for i, p in enumerate(pages) if len(p) < 20]
        if blank and len(blank) >= max(1, n // 3):          # mostly pictures: a scan
            if not has_ocr():
                if len(blank) == n:
                    raise DocumentError(f"{path.name} is a scan: pictures of pages, with no text inside. "
                                        f"{OCR_HELP}")
                note = f"{len(blank)} pages are pictures and were skipped. {OCR_HELP}"
            else:
                for k, i in enumerate(blank[:MAX_OCR_PAGES], 1):
                    if stop():
                        raise DocumentError("Stopped reading.")
                    pages[i] = _ocr_page(pdf, i)
                    progress(k, min(len(blank), MAX_OCR_PAGES))
                note = f"{min(len(blank), MAX_OCR_PAGES)} scanned pages were read with OCR; expect a few wrong letters."
                if len(blank) > MAX_OCR_PAGES:
                    note += f" {len(blank) - MAX_OCR_PAGES} more were skipped."
        return Document(path.name, pages, str(path), "page", note)
    finally:
        pdf.close()


OCR_HELP = "Install the free text reader with: sudo apt install tesseract-ocr"


def has_ocr() -> bool:
    return shutil.which("tesseract") is not None


def _tesseract(image: Path) -> str:
    try:
        r = subprocess.run(["tesseract", str(image), "stdout", "--psm", "3"],
                           capture_output=True, timeout=120)
    except (OSError, subprocess.SubprocessError) as exc:
        raise DocumentError(f"The text reader (tesseract) failed: {exc}") from exc
    return tidy(r.stdout.decode("utf-8", "replace"))


def _ocr_page(pdf, i: int) -> str:
    from PySide6.QtCore import QSize
    from PySide6.QtGui import QImage, QPainter

    size = pdf.pagePointSize(i) * (OCR_DPI / 72)
    page = pdf.render(i, QSize(round(size.width()), round(size.height())))
    paper = QImage(page.size(), QImage.Format_RGB32)        # pages come back transparent
    paper.fill(0xFFFFFFFF)
    p = QPainter(paper)
    p.drawImage(0, 0, page)
    p.end()
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "page.png"
        paper.save(str(f))
        return _tesseract(f)


def _docx(path: Path) -> Document:
    import docx

    doc = docx.Document(str(path))
    out = []
    for block in doc.iter_inner_content():                  # paragraphs and tables, in order
        if hasattr(block, "rows"):
            rows = [" | ".join(c.text.strip().replace("\n", " ") for c in row.cells) for row in block.rows]
            out.append("\n".join(rows))
        elif block.text.strip():
            style = (block.style.name if block.style else "") or ""
            level = re.match(r"Heading (\d)", style)
            mark = "#" * int(level.group(1)) + " " if level else "- " if style.startswith("List") else ""
            out.append(mark + block.text.strip())
    return Document(path.name, ["\n\n".join(out)], str(path))


def _pptx(path: Path) -> Document:
    import pptx

    def words(shapes):
        for sh in shapes:
            if sh.shape_type == 6:                          # a group: look inside
                yield from words(sh.shapes)
            elif getattr(sh, "has_table", False) and sh.has_table:
                yield "\n".join(" | ".join(c.text.strip() for c in row.cells) for row in sh.table.rows)
            elif sh.has_text_frame and sh.text_frame.text.strip():
                yield sh.text_frame.text.strip()

    pages = []
    for slide in pptx.Presentation(str(path)).slides:
        body = list(words(slide.shapes))
        if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
            notes = slide.notes_slide.notes_text_frame.text.strip()
            if notes:
                body.append("Speaker notes: " + notes)
        pages.append("\n\n".join(body))
    return Document(path.name, pages, str(path), "slide")


def read_document(path: str | Path, progress=lambda done, total: None, stop=lambda: False) -> Document:
    """Read any supported file, or raise DocumentError with something useful to say."""
    path = Path(path)
    ext = path.suffix.lower()
    try:
        size = path.stat().st_size
    except OSError as exc:
        raise DocumentError(f"Can't open {path.name}: {exc.strerror}") from exc
    if size > MAX_BYTES:
        raise DocumentError(f"{path.name} is over {MAX_BYTES // 1_000_000} MB, which is too big to read here.")
    if ext in OLD_OFFICE:
        raise DocumentError(f"Plevel can't read {ext} files. Open {path.name} in LibreOffice, "
                            f"save it as {OLD_OFFICE[ext]} and attach that.")
    try:
        if ext == ".pdf":
            doc = _pdf(path, progress, stop)
        elif ext == ".docx":
            doc = _docx(path)
        elif ext == ".pptx":
            doc = _pptx(path)
        elif ext in PICTURES:
            if not has_ocr():
                raise DocumentError(f"Reading text from a picture needs a text reader. {OCR_HELP}")
            doc = Document(path.name, [_tesseract(path)], str(path), note="Read with OCR; expect a few wrong letters.")
        else:
            raw = path.read_bytes()
            if b"\0" in raw[:4096] and ext not in TEXT_EXTS:
                raise DocumentError(f"{path.name} isn't a text file. Plevel reads PDF, Word (.docx), "
                                    "PowerPoint (.pptx), text, code and pictures of text.")
            doc = Document(path.name, [raw.decode("utf-8", "replace").replace("\0", "")], str(path))
    except DocumentError:
        raise
    except ImportError as exc:
        raise DocumentError(f"Plevel is missing a part it needs ({exc.name}). Run ./install.sh once.") from exc
    except Exception as exc:                                # damaged or unusual files
        raise DocumentError(f"{path.name} could not be read: {exc}") from exc
    if not any(p.strip() for p in doc.pages):
        raise DocumentError(f"No text was found in {path.name}.")
    return doc
