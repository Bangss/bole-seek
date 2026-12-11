import os
import re
from functools import lru_cache
from html import escape
from io import BytesIO
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from docx import Document
from docx.opc.exceptions import PackageNotFoundError
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor
from docx.table import Table
from docx.text.paragraph import Paragraph as WordParagraph
from lxml.etree import XMLSyntaxError
from pypdf import PdfReader
from pypdf.errors import PyPdfError
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont, TTFError
from reportlab.platypus import Paragraph, SimpleDocTemplate

from .config import DATA_DIR, MAX_TEXT
from .models import new_id
from .schemas import ResumeContent


DOCX_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
MIME_TYPES = {"pdf": "application/pdf", "docx": DOCX_TYPE}
HEADINGS = {
    "profile": ("基本信息", "个人信息", "联系方式", "求职意向", "个人简介", "个人优势", "自我评价", "Profile", "Summary"),
    "work": ("工作经历", "工作经验", "实习经历", "工作履历", "Experience", "Work Experience"),
    "project": ("项目经历", "项目经验", "个人项目", "Projects"),
    "education": ("教育经历", "教育背景", "教育经验", "学历", "Education"),
    "skill": ("专业技能", "技术栈", "技能", "技能特长", "Skills", "Technical Skills"),
    "other": ("证书", "荣誉", "获奖情况", "其他", "Certifications", "Awards"),
}
HEADER_MAP = {heading.casefold(): kind for kind, headings in HEADINGS.items() for heading in headings}
HEADING_PREFIX = re.compile(r"^\s*(?:#{1,6}\s*|(?:[一二三四五六七八九十]+|\d+)[、.．]\s*)")
BULLET_START = re.compile(r"^(?:[•·▪●○■◆◇▶►\-–—*]\s*|\(?\d+[.)、）]\s*|[（(][一二三四五六七八九十]+[）)]\s*|[一二三四五六七八九十]+[、.．]\s*)")
LABEL_START = re.compile(r"^[\u4e00-\u9fa5A-Za-z0-9]{2,10}\s*[:：]")
DATE_START = re.compile(r"^(?:19|20)\d{2}[./年\-]|^至今")
SENTENCE_END = re.compile(r"[。！？.!?；;]$")
DASH_END = re.compile(r"[-–—~～至]\s*$")


def _is_heading_line(line: str) -> bool:
    clean = HEADING_PREFIX.sub("", line).strip()
    heading = re.split(r"[:：]", clean, maxsplit=1)[0].strip()
    return heading.casefold() in HEADER_MAP


def merge_pdf_lines(text: str) -> str:
    merged: list[str] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if not merged:
            merged.append(line)
            continue
        prev = merged[-1]
        if DASH_END.search(prev) and DATE_START.match(line):
            merged[-1] = f"{prev} {line}"
            continue
        starts_new = (
            _is_heading_line(line)
            or _is_heading_line(prev)
            or bool(BULLET_START.match(line))
            or bool(LABEL_START.match(line))
            or "|" in line
            or bool(SENTENCE_END.search(prev))
            or (len(prev) <= 18 and not prev.endswith(("、", "，", ",")))
            or ("|" in prev and not DASH_END.search(prev))
        )
        if starts_new:
            merged.append(line)
        else:
            joiner = " " if (prev[-1].isascii() and prev[-1].isalnum() and line[0].isascii() and line[0].isalnum()) else ""
            merged[-1] = f"{prev}{joiner}{line}"
    return "\n".join(merged)


class DocumentError(ValueError):
    pass


def read_resume(kind: str, data: bytes) -> str:
    try:
        if kind == "pdf":
            if not data.startswith(b"%PDF-"):
                raise DocumentError("文件内容与 PDF 格式不符。")
            reader = PdfReader(BytesIO(data))
            if reader.is_encrypted:
                raise DocumentError("加密 PDF 请解密后导入，或粘贴其中的文本。")
            if len(reader.pages) > 60:
                raise DocumentError("简历 PDF 最多 60 页。")
            text = merge_pdf_lines("\n".join(page.extract_text() or "" for page in reader.pages))
        else:
            if not data.startswith(b"PK\x03\x04"):
                raise DocumentError("文件内容与 DOCX 格式不符。")
            with ZipFile(BytesIO(data)) as archive:
                if "word/document.xml" not in archive.namelist():
                    raise DocumentError("文件内容与 DOCX 格式不符。")
                if sum(file.file_size for file in archive.infolist()) > 40 * 1024 * 1024:
                    raise DocumentError("DOCX 解压后的内容过大。")
            text = "\n".join(docx_text(data))
    except (PyPdfError, BadZipFile, PackageNotFoundError, XMLSyntaxError, KeyError, OSError, ValueError) as error:
        if isinstance(error, DocumentError):
            raise
        raise DocumentError("文件暂时无法解析，可粘贴原文继续。") from error
    return clean_text(text)


def docx_text(data: bytes):
    for block in Document(BytesIO(data)).iter_inner_content():
        if isinstance(block, WordParagraph):
            yield block.text
        elif isinstance(block, Table):
            for row in block.rows:
                # Merged cells can appear more than once in a row.
                visited = set()
                for cell in row.cells:
                    if cell._tc not in visited:
                        visited.add(cell._tc)
                        yield cell.text


def clean_text(text: str) -> str:
    text = re.sub(r"[\x00-\x08\x0b-\x0c\x0e-\x1f]", "", text).strip()
    if len(text) > MAX_TEXT:
        raise DocumentError("简历文字超过 60,000 字，请分段粘贴或精简内容。")
    return text


def resume_lines(text: str) -> list[str]:
    lines = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        lines.extend(line[start:start + 2000] for start in range(0, len(line), 2000))
    if len(lines) > 500:
        raise DocumentError("简历条目超过 500 项，请减少空白分段或精简内容。")
    return lines


def structure_resume(lines: list[str], inferred: dict[int, str] | None = None) -> ResumeContent:
    sections: list[dict] = []
    kind, title = "profile", "基本信息"
    active = None
    for index, line in enumerate(lines):
        clean = HEADING_PREFIX.sub("", line).strip()
        heading, *inline = re.split(r"[:：]", clean, maxsplit=1)
        heading = heading.strip()
        known = HEADER_MAP.get(heading.casefold())
        if known:
            kind, title, active = known, heading, None
            if not inline or not inline[0].strip():
                continue
            line = inline[0].strip()
        else:
            classified = (inferred or {}).get(index)
            if classified and classified != kind:
                kind, title, active = classified, HEADINGS[classified][0], None
        if active is None:
            active = {"id": new_id(), "kind": kind, "title": title, "items": []}
            sections.append(active)
        active["items"].append({"id": new_id(), "text": line})
    if len(sections) > 80:
        raise DocumentError("简历栏目超过 80 项，请精简内容。")
    return ResumeContent(sections=sections)


def source_path(key: str) -> Path:
    return DATA_DIR / "sources" / key


def filename(title: str, format: str) -> str:
    clean = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", title).strip(". ")[:100]
    return f"{clean or '简历'}.{format}"


def export_resume(content: ResumeContent, format: str) -> bytes:
    return render_pdf(content) if format == "pdf" else render_docx(content)


@lru_cache
def pdf_font() -> str:
    configured = os.getenv("BOLE_PDF_FONT")
    windows = Path(os.getenv("WINDIR", "C:/Windows")) / "Fonts"
    options = [Path(configured)] if configured else [
        windows / "simsun.ttc", windows / "simhei.ttf",
        Path("/usr/share/fonts/truetype/wqy/wqy-microhei.ttc"),
        Path("/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc"),
    ]
    for path in options:
        if path.is_file():
            try:
                font = TTFont("BoleCJK", str(path))
                if all(ord(char) in font.face.charToGlyph for char in "中文简历"):
                    pdfmetrics.registerFont(font)
                    return "BoleCJK"
            except (TTFError, OSError):
                pass
    raise DocumentError("PDF 导出需要可嵌入的中文 TrueType 字体，请配置 BOLE_PDF_FONT。")


def render_pdf(content: ResumeContent) -> bytes:
    stream = BytesIO()
    font = pdfmetrics.getFont(pdf_font())
    heading = ParagraphStyle(
        "Section", fontName=font.fontName, fontSize=13, leading=19,
        textColor=colors.HexColor("#17513e"), spaceBefore=12, spaceAfter=5,
        keepWithNext=True, wordWrap="CJK",
    )
    body = ParagraphStyle(
        "Body", fontName=font.fontName, fontSize=10.5, leading=16,
        textColor=colors.HexColor("#18271f"), spaceAfter=5, wordWrap="CJK",
    )
    strings = [text for section in content.sections for text in (section.title, *(point.text for point in section.items))]
    if any(ord(char) not in font.face.charToGlyph for text in strings for char in text if not char.isspace()):
        raise DocumentError("当前 PDF 字体缺少部分字符，可改用 DOCX 或配置覆盖所需字符的中文字体。")
    story = []
    for section in content.sections:
        story.append(Paragraph(escape(section.title), heading))
        for point in section.items:
            story.append(Paragraph(escape(point.text).replace("\n", "<br/>"), body))
    document = SimpleDocTemplate(
        stream, pagesize=A4, leftMargin=43, rightMargin=43, topMargin=35, bottomMargin=38,
        title="简历",
    )
    document.build(story)
    return stream.getvalue()


def render_docx(content: ResumeContent) -> bytes:
    document = Document()
    page = document.sections[0]
    page.top_margin = Pt(35)
    page.bottom_margin = Pt(38)
    page.left_margin = page.right_margin = Inches(0.6)
    for style_name, size in (("Normal", 10.5), ("Heading 1", 13)):
        style = document.styles[style_name]
        style.font.name = "SimSun"
        style.font.size = Pt(size)
        style.element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "宋体")
        style.paragraph_format.space_after = Pt(5)
    document.styles["Normal"].paragraph_format.line_spacing = Pt(16)
    document.styles["Heading 1"].font.color.rgb = RGBColor.from_string("17513E")
    for section in content.sections:
        document.add_heading(section.title, level=1)
        for point in section.items:
            document.add_paragraph(point.text)
    stream = BytesIO()
    document.save(stream)
    return stream.getvalue()
