"""Turns a model's Markdown into real files: Word (.docx), PowerPoint (.pptx) and PDF.

Small models are bad at producing office formats but good at Markdown, so the model writes an
outline in Markdown and this file does the layout. The results use proper Word styles and real
PowerPoint placeholders, so they stay easy to edit.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from pathlib import Path

import markdown

from .render import normalize_lists

INK, BODY, BLUE, PALE = "14212E", "33424F", "2456E6", "EDF2F7"
FONT, MONO = "Calibri", "Consolas"


def clean_document(text: str) -> str:
    """Take the document out of the things models like to wrap around it."""
    text = text.strip()
    m = re.search(r"^```(?:markdown|md)?[ \t]*\n(.*?)\n```[ \t]*$", text, re.S | re.M)
    if m and "# " in m.group(1) and len(m.group(0)) > 0.5 * len(text):
        text = m.group(1).strip()
    elif re.match(r"```(?:markdown|md)[ \t]*\n", text):         # opened a fence, never closed it
        text = text.split("\n", 1)[1].strip()
    first = re.search(r"^#{1,3} ", text, re.M)
    if first and 0 < first.start() < 300 and "\n\n" in text[:first.start() + 1]:
        intro = text[:first.start()]                            # "Sure! Here is your document:"
        if re.match(r"\s*(sure|certainly|of course|here|okay|ok\b|absolutely|below)", intro, re.I):
            text = text[first.start():]
    return text


def plain(text: str) -> str:
    """Inline Markdown without its marks."""
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"(\*\*|__)(.+?)\1", r"\2", text)
    text = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"\1", text)
    text = re.sub(r"(?<!\w)_(?!\s)(.+?)(?<!\s)_(?!\w)", r"\1", text)
    return text.replace("`", "").strip()


def title_of(text: str, fallback: str = "Document") -> str:
    m = re.search(r"^#{1,2} +(.+)$", text, re.M)
    return plain(m.group(1).strip("# ")) if m else fallback


def file_name(title: str) -> str:
    name = re.sub(r"[^\w \-]", "", title).strip()
    return re.sub(r"\s+", " ", name)[:60].strip() or "Document"


def free_path(folder: Path, name: str, ext: str) -> Path:
    """A path that doesn't exist yet: Report.docx, then Report 2.docx, ..."""
    folder.mkdir(parents=True, exist_ok=True)
    path, n = folder / f"{name}{ext}", 2
    while path.exists():
        path, n = folder / f"{name} {n}{ext}", n + 1
    return path


def _tree(text: str):
    import lxml.html

    html = markdown.markdown(normalize_lists(text), extensions=["tables", "sane_lists", "fenced_code"])
    return lxml.html.fragment_fromstring(html, create_parent="div")


# ------------------------------------------------------------------- Word
def to_docx(text: str, path: str | Path) -> None:
    import docx
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Cm, Pt, RGBColor

    text = clean_document(text)
    doc = docx.Document()
    page = doc.sections[0]
    page.page_width, page.page_height = Cm(21), Cm(29.7)
    page.left_margin = page.right_margin = Cm(2.4)
    page.top_margin = page.bottom_margin = Cm(2.2)

    def style(name, size, colour, bold=None, before=0, after=0, line=None):
        st = doc.styles[name]
        st.font.name, st.font.size, st.font.color.rgb = FONT, Pt(size), RGBColor.from_string(colour)
        fonts = st.element.get_or_add_rPr().get_or_add_rFonts()
        for a in ("w:asciiTheme", "w:hAnsiTheme", "w:eastAsiaTheme", "w:cstheme"):
            fonts.attrib.pop(qn(a), None)           # the theme font would win over ours
        for a in ("w:ascii", "w:hAnsi", "w:cs"):
            fonts.set(qn(a), FONT)
        if bold is not None:
            st.font.bold = bold
        fmt = st.paragraph_format
        fmt.space_before, fmt.space_after = Pt(before), Pt(after)
        if line:
            fmt.line_spacing = line

    style("Normal", 11, BODY, after=8, line=1.15)
    style("Title", 26, INK, True, after=14)
    border = doc.styles["Title"].element.pPr.find(qn("w:pBdr"))
    if border is not None:
        doc.styles["Title"].element.pPr.remove(border)
    for level, size, before in ((1, 17, 20), (2, 14, 14), (3, 12, 10), (4, 11, 8)):
        style(f"Heading {level}", size, INK, True, before, 4)
    for name in ("List Bullet", "List Number", "List Bullet 2", "List Number 2", "List Bullet 3", "List Number 3"):
        style(name, 11, BODY, after=3)

    def shade(target, colour):
        el = OxmlElement("w:shd")
        el.set(qn("w:val"), "clear")
        el.set(qn("w:color"), "auto")
        el.set(qn("w:fill"), colour)
        target.append(el)

    def link(par, label, url):
        rid = doc.part.relate_to(url, docx.opc.constants.RELATIONSHIP_TYPE.HYPERLINK, is_external=True)
        h = OxmlElement("w:hyperlink")
        h.set(qn("r:id"), rid)
        run = par.add_run(label)
        run.font.color.rgb, run.font.underline = RGBColor.from_string(BLUE), True
        h.append(run._r)
        par._p.append(h)

    def inline(par, el, bold=False, italic=False, code=False):
        def add(s):
            if s:
                run = par.add_run(re.sub(r"[ \t]*\n[ \t]*", " ", s))
                run.bold, run.italic = bold or None, italic or None
                if code:
                    run.font.name, run.font.size = MONO, Pt(10)
        add(el.text)
        for ch in el:
            if ch.tag in ("ul", "ol", "p", "pre", "table"):
                pass                                # block children are handled by the caller
            elif ch.tag == "br":
                par.add_run().add_break()
            elif ch.tag == "a" and re.match(r"https?://|mailto:", ch.get("href", "")):
                link(par, ch.text_content(), ch.get("href"))
            else:
                inline(par, ch, bold or ch.tag in ("strong", "b"), italic or ch.tag in ("em", "i"), code or ch.tag == "code")
            add(ch.tail)

    def new_list_number():
        """Word keeps counting from one list to the next unless each list gets its own number."""
        numbering = doc.part.numbering_part.element
        used = doc.styles["List Number"].element.pPr.numPr.numId.val
        abstract = next(n.abstractNumId.val for n in numbering.num_lst if n.numId == used)
        num = numbering.add_num(abstract)
        num.add_lvlOverride(0).add_startOverride(1)
        return num.numId

    def lists(el, depth=1):
        ordered = el.tag == "ol"
        name = ("List Number" if ordered else "List Bullet") + (f" {min(depth, 3)}" if depth > 1 else "")
        num_id = new_list_number() if ordered and depth == 1 else None
        for li in el.findall("li"):
            par = doc.add_paragraph(style=name)
            if num_id:
                num = par._p.get_or_add_pPr().get_or_add_numPr()
                num.get_or_add_ilvl().val = 0
                num.get_or_add_numId().val = num_id
            inline(par, li)
            for ch in li:
                if ch.tag == "p":
                    if par.text.strip():
                        par.add_run().add_break()
                    inline(par, ch)
                elif ch.tag in ("ul", "ol"):
                    lists(ch, depth + 1)
                elif ch.tag in ("pre", "table"):
                    block(ch)

    def table(el):
        rows = [r.findall("th") + r.findall("td") for r in el.iter("tr")]
        if not rows or not rows[0]:
            return
        cols = max(len(r) for r in rows)
        t = doc.add_table(rows=len(rows), cols=cols)
        t.style = "Table Grid"
        borders = OxmlElement("w:tblBorders")
        for side in ("top", "bottom", "insideH"):
            b = OxmlElement(f"w:{side}")
            for k, v in (("val", "single"), ("sz", "4"), ("color", "C9D5E0")):
                b.set(qn(f"w:{k}"), v)
            borders.append(b)
        for side in ("left", "right", "insideV"):
            b = OxmlElement(f"w:{side}")
            b.set(qn("w:val"), "nil")
            borders.append(b)
        t._tbl.tblPr.append(borders)
        for i, row in enumerate(rows):
            for j, cell in enumerate(row):
                c = t.cell(i, j)
                par = c.paragraphs[0]
                par.paragraph_format.space_after = Pt(3)
                par.paragraph_format.space_before = Pt(3)
                inline(par, cell, bold=i == 0)
                if i == 0:
                    shade(c._tc.get_or_add_tcPr(), PALE)
        if len(rows) > 1:                           # repeat the header row on every page
            head = t.rows[0]._tr.get_or_add_trPr()
            head.append(OxmlElement("w:tblHeader"))
        doc.add_paragraph().paragraph_format.space_after = Pt(4)

    started = False

    def block(el):
        nonlocal started
        tag = el.tag
        if tag == "h1" and not started:
            inline(doc.add_paragraph(style="Title"), el)
        elif re.fullmatch(r"h[1-6]", tag):
            # after the title, "##" is the first level of heading in the document
            level = int(tag[1]) - (1 if titled and tag != "h1" else 0)
            inline(doc.add_paragraph(style=f"Heading {max(1, min(level, 4))}"), el)
        elif tag == "p":
            inline(doc.add_paragraph(), el)
        elif tag in ("ul", "ol"):
            lists(el)
        elif tag == "table":
            table(el)
        elif tag == "pre":
            par = doc.add_paragraph()
            shade(par._p.get_or_add_pPr(), PALE)
            par.paragraph_format.line_spacing = 1.0
            lines = el.text_content().rstrip("\n").split("\n")
            for i, ln in enumerate(lines):
                run = par.add_run(ln)
                run.font.name, run.font.size = MONO, Pt(9.5)
                if i < len(lines) - 1:
                    run.add_break()
        elif tag == "blockquote":
            for ch in el:
                if ch.tag == "p":
                    par = doc.add_paragraph()
                    par.paragraph_format.left_indent = Cm(0.8)
                    inline(par, ch, italic=True)
                else:
                    block(ch)
        elif tag == "hr":
            pass                                    # space between sections already does this job
        else:
            inline(doc.add_paragraph(), el)
        started = True

    tree = _tree(text)
    titled = len(tree) > 0 and tree[0].tag == "h1"
    for el in tree:
        block(el)

    # page number in the footer
    par = page.footer.paragraphs[0]
    par.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    for kind, words in (("begin", None), (None, "PAGE"), ("end", None)):
        run = par.add_run()
        run.font.size, run.font.color.rgb = Pt(9), RGBColor.from_string("536678")
        if kind:
            el = OxmlElement("w:fldChar")
            el.set(qn("w:fldCharType"), kind)
        else:
            el = OxmlElement("w:instrText")
            el.text = words
        run._r.append(el)
    doc.core_properties.title = title_of(text)
    doc.core_properties.author = ""
    doc.core_properties.comments = ""
    doc.save(str(path))


# ------------------------------------------------------------- PowerPoint
@dataclass
class Slide:
    title: str
    bullets: list[tuple[int, str]] = field(default_factory=list)    # (level, text)
    table: list[list[str]] = field(default_factory=list)
    code: str = ""
    notes: str = ""


@dataclass
class Deck:
    title: str
    subtitle: str = ""
    slides: list[Slide] = field(default_factory=list)


_NOTE = re.compile(r"^\W*(speaker )?notes?\W*:\W*", re.I)
_LABEL = re.compile(r"^\s*(?:slide|page)\s*\d+\s*[:.\-–)]*\s*", re.I)


def _heading(text: str) -> str:
    return _LABEL.sub("", plain(text.strip("# "))) or plain(text.strip("# "))


def parse_deck(text: str) -> Deck:
    """Read an outline: `# Talk`, `## Slide`, bullets, `Notes:`. Forgiving, because small
    models improvise: other heading levels, "Slide 3:" labels, bold titles and prose all work."""
    text = clean_document(text)
    lines = normalize_lists(text).split("\n")
    if not any(re.match(r"^#{1,6} ", ln) for ln in lines):      # titles in bold, or "Slide 2: ..."
        lines = ["## " + ln.strip().strip("*") if re.fullmatch(r"\s*\*\*[^*]+\*\*:?\s*", ln) or _LABEL.match(ln.strip("* "))
                 else ln for ln in lines]
    levels = sorted({len(m.group(1)) for ln in lines if (m := re.match(r"^(#{1,6}) ", ln))})
    firsts = [ln for ln in lines if re.match(r"^#{1,6} ", ln)]
    # usually # is the talk and ## a slide; some models use one level for everything
    single = len(levels) <= 1
    slide_level = (levels or [2])[0] if single else levels[1]
    if not single and sum(1 for ln in firsts if ln.startswith("#" * levels[0] + " ")) > 1:
        slide_level = levels[0]
    deck, slide, in_code, in_notes = Deck(""), None, False, False
    for at, ln in enumerate(lines):
        if ln.strip().startswith("```"):
            in_code = not in_code
            in_notes = False
            continue
        if in_code:
            if slide is None:
                slide = Slide(deck.title or "Code")
                deck.slides.append(slide)
            slide.code += ln + "\n"
            continue
        h = re.match(r"^(#{1,6}) +(.+)$", ln)
        if h:
            in_notes = False
            level, words = len(h.group(1)), _heading(h.group(2))
            if not deck.title and level <= slide_level:
                deck.title = words
                after = next((x.strip() for x in lines[at + 1:] if x.strip()), "")
                if not (single and re.match(r"[-*+•|]|\d+[.)]|```", after)):
                    continue                        # a title page; otherwise it is the first slide too
            if level <= slide_level:
                slide = Slide(words)
                deck.slides.append(slide)
            elif slide is not None:
                slide.bullets.append((0, words))
            continue
        body = ln.strip()
        if not body:
            continue
        if re.fullmatch(r"[-*_=]{3,}", body):
            in_notes = False
            continue
        if _NOTE.match(body) and slide is not None:
            in_notes = True
            slide.notes = (slide.notes + " " + plain(_NOTE.sub("", body))).strip()
            continue
        item = re.match(r"^(\s*)(?:[-*+•]|\d+[.)])\s+(.*)$", ln)
        if in_notes and not item:
            slide.notes += " " + plain(body)
            continue
        in_notes = False
        if slide is None:
            if not item and len(plain(body)) < 160 and not deck.subtitle:
                deck.subtitle = re.sub(r"^subtitle:\s*", "", plain(body), flags=re.I)
                continue
            slide = Slide("Overview")
            deck.slides.append(slide)
        if body.startswith("|") and body.endswith("|"):
            cells = [plain(c) for c in body.strip("|").split("|")]
            if not all(re.fullmatch(r":?-{2,}:?", c.strip()) for c in cells):
                slide.table.append(cells)
        elif item:
            slide.bullets.append((min(len(item.group(1)) // 4, 2), plain(item.group(2))))
        else:
            slide.bullets.append((0, plain(body)))
    deck.title = deck.title or "Presentation"
    if not deck.slides and text.strip():
        deck.slides = [Slide(deck.title, [(0, deck.subtitle)] if deck.subtitle else [])]
    return deck


def _split(slide: Slide) -> list[Slide]:
    """Give a crowded slide a second one instead of shrinking its text until nobody can read it."""
    most, chars = (4, 280) if slide.table or slide.code else (7, 520)
    blocks: list[list[tuple[int, str]]] = []            # a bullet and what is indented under it
    for b in slide.bullets:
        if b[0] == 0 or not blocks:
            blocks.append([])
        blocks[-1].append(b)
    size = lambda bl: max(sum(len(b) for b in bl) / most, sum(len(t) for b in bl for _, t in b) / chars)
    pages = max(1, math.ceil(size(blocks) - 0.01))
    rows: list[list[tuple[int, str]]] = [[]]
    for i, b in enumerate(blocks):
        if rows[-1] and len(rows) < pages and size(blocks[:i + 1]) > len(rows) * size(blocks) / pages + 0.02:
            rows.append([])                             # even halves, never one lonely line at the end
        rows[-1] += b
    out = [Slide(slide.title, rows[0], notes=slide.notes)]
    out += [Slide(f"{slide.title} (continued)", r) for r in rows[1:]]
    if (slide.table or slide.code) and rows[0]:                 # tables and code get their own slide
        out.append(Slide(slide.title, table=slide.table, code=slide.code))
    else:
        out[0].table, out[0].code = slide.table, slide.code
    return out


def to_pptx(text: str, path: str | Path) -> int:
    """Write the deck and return how many slides it has."""
    import pptx
    from pptx.dml.color import RGBColor
    from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
    from pptx.oxml.ns import qn
    from pptx.util import Emu, Inches, Pt

    deck = parse_deck(text)
    prs = pptx.Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    rgb = RGBColor.from_string
    cover, content = prs.slide_layouts[0], prs.slide_layouts[1]

    def place(shape, x, y, w, h):
        shape.left, shape.top, shape.width, shape.height = Inches(x), Inches(y), Inches(w), Inches(h)

    # The built-in layouts are 4:3. Move their placeholders once and every slide follows, also
    # the ones added later in PowerPoint.
    for layout in (prs.slide_master, cover, content):
        for ph in list(layout.placeholders):
            kind = ph.placeholder_format.type
            if ph.placeholder_format.idx in (10, 11, 12) or kind in (13, 15, 16):
                ph._element.getparent().remove(ph._element)     # date, footer, number
    for layout in (prs.slide_master, content):
        for ph in layout.placeholders:
            if ph.placeholder_format.type == 1:                 # title
                place(ph, 0.8, 0.55, 11.7, 1.1)
            else:
                place(ph, 0.8, 1.9, 11.7, 4.9)
    for ph in cover.placeholders:
        if ph.placeholder_format.idx == 0:
            place(ph, 0.8, 2.0, 11.0, 2.2)
        else:
            place(ph, 0.8, 4.4, 11.0, 1.2)

    def write(par, words, size, colour, bold=False):
        run = par.add_run()
        run.text = words
        run.font.size, run.font.bold, run.font.name = Pt(size), bold, FONT
        run.font.color.rgb = rgb(colour)
        par.alignment = PP_ALIGN.LEFT

    def title(shape, words, size, colour, anchor):
        shape.text_frame.word_wrap = True
        shape.text_frame.vertical_anchor = anchor
        write(shape.text_frame.paragraphs[0], words, size, colour, True)

    s = prs.slides.add_slide(cover)
    s.background.fill.solid()
    s.background.fill.fore_color.rgb = rgb(INK)
    n = len(deck.title)
    title(s.shapes.title, deck.title, 48 if n < 40 else 40 if n < 80 else 32, "FFFFFF", MSO_ANCHOR.BOTTOM)
    sub = s.placeholders[1]
    if deck.subtitle:
        sub.text_frame.word_wrap = True
        write(sub.text_frame.paragraphs[0], deck.subtitle, 22, "B9CDFF")
    else:
        sub._element.getparent().remove(sub._element)

    for slide in [part for sl in deck.slides for part in _split(sl)]:
        s = prs.slides.add_slide(content)
        title(s.shapes.title, slide.title, 32 if len(slide.title) < 55 else 26, INK, MSO_ANCHOR.MIDDLE)
        body = s.placeholders[1]
        top = 1.9
        if slide.bullets:
            chars = sum(len(t) for _, t in slide.bullets)
            size = 30 if len(slide.bullets) <= 5 and chars < 200 else 25 if len(slide.bullets) <= 6 and chars < 360 else 21
            frame = body.text_frame
            frame.word_wrap = True
            for i, (level, words) in enumerate(slide.bullets):
                par = frame.paragraphs[0] if i == 0 else frame.add_paragraph()
                par.level = level
                par.space_after = Pt(size * 0.45)
                write(par, words, size - 3 * level, BODY)
                props = par._p.get_or_add_pPr()
                props.set("marL", str(Inches(0.35 + 0.4 * level)))
                props.set("indent", str(-Inches(0.35)))
                colour = props.makeelement(qn("a:buClr"), {})
                colour.append(colour.makeelement(qn("a:srgbClr"), {"val": BLUE}))
                props.insert_element_before(colour, "a:buSzTx", "a:buFont", "a:buChar", "a:tabLst", "a:defRPr", "a:extLst")
            if slide.table or slide.code:
                height = min(2.6, 0.55 * len(slide.bullets) + 0.2)
                place(body, 0.8, top, 11.7, height)
                top += height + 0.2
        else:
            body._element.getparent().remove(body._element)
        if slide.table:
            cols = max(len(r) for r in slide.table)
            rows = slide.table[:12]
            roomy = cols <= 4 and len(rows) <= 6
            t = s.shapes.add_table(len(rows), cols, Inches(0.8), Inches(top), Inches(11.7),
                                   Emu(int(Inches(0.75 if roomy else 0.48)) * len(rows))).table
            for i, row in enumerate(rows):
                for j in range(cols):
                    cell = t.cell(i, j)
                    cell.fill.solid()
                    cell.fill.fore_color.rgb = rgb(INK if i == 0 else PALE if i % 2 == 0 else "FFFFFF")
                    cell.vertical_anchor = MSO_ANCHOR.MIDDLE
                    write(cell.text_frame.paragraphs[0], row[j] if j < len(row) else "", 20 if roomy else 14, "FFFFFF" if i == 0 else BODY, i == 0)
        elif slide.code:
            box = s.shapes.add_textbox(Inches(0.8), Inches(top), Inches(11.7), Inches(7.0 - top))
            box.fill.solid()
            box.fill.fore_color.rgb = rgb(PALE)
            box.text_frame.word_wrap = True
            code = slide.code.rstrip("\n").split("\n")
            size = 20 if len(code) <= 10 else 16 if len(code) <= 15 else 12 if len(code) <= 24 else 9
            for i, ln in enumerate(code[:38]):
                par = box.text_frame.paragraphs[0] if i == 0 else box.text_frame.add_paragraph()
                write(par, ln or " ", size, INK)
                par.runs[0].font.name = MONO
        if slide.notes:
            s.notes_slide.notes_text_frame.text = slide.notes
    prs.core_properties.title = deck.title
    prs.core_properties.author = ""
    prs.save(str(path))
    return len(prs.slides)


# -------------------------------------------------------------------- PDF
def to_pdf(text: str, path: str | Path) -> None:
    from PySide6.QtCore import QMarginsF
    from PySide6.QtGui import QPageLayout, QPageSize, QPdfWriter, QTextDocument

    text = clean_document(text)
    html = markdown.markdown(normalize_lists(text), extensions=["tables", "sane_lists", "fenced_code"])
    html = html.replace("<table>", '<table border="1" cellspacing="0" cellpadding="6" width="100%" '
                                   'style="border-collapse:collapse; border-color:#C9D5E0;">')
    writer = QPdfWriter(str(path))
    writer.setPageSize(QPageSize(QPageSize.A4))
    writer.setPageMargins(QMarginsF(20, 18, 20, 18), QPageLayout.Millimeter)
    writer.setTitle(title_of(text))
    doc = QTextDocument()
    doc.setDefaultStyleSheet(
        f"body {{ font-family: Carlito, Calibri, 'Hanken Grotesk', sans-serif; font-size: 11pt; color: #{BODY}; }}"
        f"h1 {{ font-size: 24pt; color: #{INK}; }} h2 {{ font-size: 16pt; color: #{INK}; }}"
        f"h3 {{ font-size: 13pt; color: #{INK}; }} p, li {{ line-height: 135%; }}"
        f"pre, code {{ font-family: 'JetBrains Mono', monospace; font-size: 9pt; background-color: #{PALE}; }}"
        f"pre {{ white-space: pre-wrap; }} th {{ background-color: #{PALE}; }}")
    doc.setHtml(f"<body>{html}</body>")
    doc.print_(writer)


FORMATS = {
    "word": (".docx", "Word document", to_docx),
    "slides": (".pptx", "Presentation", to_pptx),
    "pdf": (".pdf", "PDF", to_pdf),
    "markdown": (".md", "Markdown", lambda text, path: Path(path).write_text(text + "\n", encoding="utf-8")),
}


def save(kind: str, text: str, path: str | Path) -> None:
    try:
        FORMATS[kind][2](text, path)
    except ImportError as exc:
        raise RuntimeError(f"Plevel is missing a part it needs ({exc.name}). Run ./install.sh once.") from exc
