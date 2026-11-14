"""PDF (reportlab) and DOCX (python-docx) generation for CVs and cover letters.

All templates are single-column with real text (no tables/images for content) so they stay ATS-parseable.
"""
import io

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt, RGBColor
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import HRFlowable, ListFlowable, ListItem, Paragraph, SimpleDocTemplate, Spacer
from xml.sax.saxutils import escape

TEMPLATES = {
    "modern": {"name": "Modern Professional", "desc": "Navy headings with teal accents; balanced for most roles.",
               "order": ["summary", "skills", "experience", "education", "certifications", "additional"],
               "accent": "#0B2545", "rule": "#13A89E", "font": "Helvetica", "center_header": False,
               "labels": {"summary": "Professional Profile", "skills": "Key Skills"}},
    "ats": {"name": "ATS Standard", "desc": "Plain black-and-white, maximum parser compatibility.",
            "order": ["summary", "experience", "skills", "education", "certifications", "additional"],
            "accent": "#000000", "rule": "#000000", "font": "Helvetica", "center_header": False,
            "labels": {"summary": "Summary", "skills": "Skills"}},
    "graduate": {"name": "Graduate CV", "desc": "Education first; for graduates and early-career candidates.",
                 "order": ["summary", "education", "skills", "experience", "certifications", "additional"],
                 "accent": "#134074", "rule": "#13A89E", "font": "Helvetica", "center_header": True,
                 "labels": {"summary": "Personal Profile", "skills": "Skills", "experience": "Work Experience"}},
    "technical": {"name": "Technical CV", "desc": "Technical skills up-front, then projects and roles.",
                  "order": ["summary", "skills", "experience", "certifications", "education", "additional"],
                  "accent": "#0B2545", "rule": "#0E7C7B", "font": "Helvetica", "center_header": False,
                  "labels": {"summary": "Profile", "skills": "Technical Skills"}},
    "experienced": {"name": "Experienced Professional", "desc": "Career history leads; for senior candidates.",
                    "order": ["summary", "experience", "skills", "certifications", "education", "additional"],
                    "accent": "#1B263B", "rule": "#13A89E", "font": "Times-Roman", "center_header": True,
                    "labels": {"summary": "Executive Summary", "skills": "Core Competencies", "experience": "Career History"}},
    "part_time": {"name": "Part-Time CV", "desc": "Skills and availability emphasised; concise history.",
                  "order": ["summary", "additional", "skills", "experience", "education", "certifications"],
                  "accent": "#134074", "rule": "#13A89E", "font": "Helvetica", "center_header": False,
                  "labels": {"summary": "Profile", "skills": "Skills", "additional": "Availability & Additional Information"}},
}
DEFAULT_LABELS = {"summary": "Profile", "skills": "Skills", "experience": "Employment History",
                  "education": "Education", "certifications": "Certifications & Training",
                  "additional": "Additional Information"}


def _label(t: dict, sec: str) -> str:
    return t["labels"].get(sec, DEFAULT_LABELS[sec])


def _dates(item: dict) -> str:
    a, b = item.get("start") or "", item.get("end") or ""
    return f"{a} – {b}" if a and b else (a or b)


# ---------------------------------------------------------------- PDF
def resume_pdf(content: dict, template: str = "modern") -> bytes:
    t = TEMPLATES.get(template, TEMPLATES["modern"])
    font, bold = t["font"], ("Times-Bold" if t["font"].startswith("Times") else "Helvetica-Bold")
    accent, rule = colors.HexColor(t["accent"]), colors.HexColor(t["rule"])
    align = TA_CENTER if t["center_header"] else TA_LEFT
    st = {
        "name": ParagraphStyle("n", fontName=bold, fontSize=20, leading=24, textColor=accent, alignment=align),
        "headline": ParagraphStyle("h", fontName=font, fontSize=11, leading=14, textColor=colors.HexColor("#333333"), alignment=align),
        "contact": ParagraphStyle("c", fontName=font, fontSize=9, leading=12, textColor=colors.HexColor("#444444"), alignment=align),
        "sec": ParagraphStyle("s", fontName=bold, fontSize=11, leading=14, textColor=accent, spaceBefore=8, spaceAfter=2),
        "body": ParagraphStyle("b", fontName=font, fontSize=9.5, leading=13),
        "role": ParagraphStyle("r", fontName=bold, fontSize=10, leading=13, spaceBefore=4),
        "meta": ParagraphStyle("m", fontName=font, fontSize=9, leading=12, textColor=colors.HexColor("#555555")),
    }
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=15 * mm, bottomMargin=15 * mm,
                            title=f"CV - {content.get('header', {}).get('name', '')}")
    h = content.get("header") or {}
    flow = [Paragraph(escape(h.get("name") or ""), st["name"])]
    if h.get("headline"):
        flow.append(Paragraph(escape(h["headline"]), st["headline"]))
    contact = "  |  ".join(escape(x) for x in [h.get("location"), h.get("email"), h.get("phone")] if x)
    flow += [Paragraph(contact, st["contact"]), Spacer(1, 4), HRFlowable(width="100%", thickness=1.2, color=rule)]

    def section(title):
        flow.append(Paragraph(escape(title.upper()), st["sec"]))
        flow.append(HRFlowable(width="100%", thickness=0.5, color=rule, spaceAfter=3))

    def bullets(items):
        return ListFlowable([ListItem(Paragraph(escape(b), st["body"]), leftIndent=10) for b in items],
                            bulletType="bullet", start="•", leftIndent=10, bulletFontSize=8)

    for sec in t["order"]:
        if sec == "summary" and content.get("summary"):
            section(_label(t, sec))
            flow.append(Paragraph(escape(content["summary"]), st["body"]))
        elif sec == "skills" and content.get("skills"):
            section(_label(t, sec))
            flow.append(Paragraph(escape("  •  ".join(content["skills"])), st["body"]))
        elif sec == "experience" and content.get("experience"):
            section(_label(t, sec))
            for e in content["experience"]:
                flow.append(Paragraph(f"{escape(e.get('title') or '')} — {escape(e.get('company') or '')}", st["role"]))
                meta = "  |  ".join(x for x in [e.get("location"), _dates(e)] if x)
                if meta:
                    flow.append(Paragraph(escape(meta), st["meta"]))
                if e.get("bullets"):
                    flow.append(bullets(e["bullets"]))
        elif sec == "education" and content.get("education"):
            section(_label(t, sec))
            for ed in content["education"]:
                line = f"<b>{escape(ed.get('qualification') or '')}</b>" + (f" — {escape(ed.get('institution'))}" if ed.get("institution") else "")
                flow.append(Paragraph(line, st["body"]))
                meta = "  |  ".join(x for x in [ed.get("grade"), _dates(ed)] if x)
                if meta:
                    flow.append(Paragraph(escape(meta), st["meta"]))
        elif sec == "certifications" and content.get("certifications"):
            section(_label(t, sec))
            flow.append(bullets([" — ".join(x for x in [c.get("name"), c.get("issuer"), str(c.get("year") or "")] if x)
                                 for c in content["certifications"]]))
        elif sec == "additional" and content.get("additional"):
            section(_label(t, sec))
            flow.append(bullets(content["additional"]))
    flow += [Spacer(1, 8), Paragraph("References available on request.", st["meta"])]
    doc.build(flow)
    return buf.getvalue()


def letter_pdf(body: str, name: str = "") -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=22 * mm, rightMargin=22 * mm, topMargin=20 * mm, bottomMargin=20 * mm,
                            title=f"Cover letter - {name}")
    style = ParagraphStyle("b", fontName="Helvetica", fontSize=10.5, leading=15, spaceAfter=9)
    flow = [Paragraph(escape(p).replace("\n", "<br/>"), style) for p in body.split("\n\n")]
    doc.build(flow)
    return buf.getvalue()


# ---------------------------------------------------------------- DOCX
def _hex(c: str) -> RGBColor:
    c = c.lstrip("#")
    return RGBColor(int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16))


def _bottom_border(paragraph, color: str):
    p = paragraph._p
    ppr = p.get_or_add_pPr()
    bdr = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    for k, v in (("w:val", "single"), ("w:sz", "6"), ("w:space", "1"), ("w:color", color.lstrip("#"))):
        bottom.set(qn(k), v)
    bdr.append(bottom)
    ppr.append(bdr)


def resume_docx(content: dict, template: str = "modern") -> bytes:
    t = TEMPLATES.get(template, TEMPLATES["modern"])
    d = Document()
    for s in d.sections:
        s.left_margin = s.right_margin = Pt(50)
        s.top_margin = s.bottom_margin = Pt(42)
    normal = d.styles["Normal"]
    normal.font.name = "Times New Roman" if t["font"].startswith("Times") else "Calibri"
    normal.font.size = Pt(10.5)
    accent = _hex(t["accent"])
    align = WD_ALIGN_PARAGRAPH.CENTER if t["center_header"] else WD_ALIGN_PARAGRAPH.LEFT
    h = content.get("header") or {}

    p = d.add_paragraph()
    p.alignment = align
    r = p.add_run(h.get("name") or "")
    r.bold, r.font.size, r.font.color.rgb = True, Pt(20), accent
    if h.get("headline"):
        p = d.add_paragraph(h["headline"])
        p.alignment = align
    p = d.add_paragraph("  |  ".join(x for x in [h.get("location"), h.get("email"), h.get("phone")] if x))
    p.alignment = align
    _bottom_border(p, t["rule"])

    def section(title):
        p = d.add_paragraph()
        p.paragraph_format.space_before = Pt(8)
        r = p.add_run(title.upper())
        r.bold, r.font.size, r.font.color.rgb = True, Pt(11), accent
        _bottom_border(p, t["rule"])

    def bullet(text):
        bp = d.add_paragraph(text, style="List Bullet")
        bp.paragraph_format.space_after = Pt(0)

    for sec in t["order"]:
        if sec == "summary" and content.get("summary"):
            section(_label(t, sec))
            d.add_paragraph(content["summary"])
        elif sec == "skills" and content.get("skills"):
            section(_label(t, sec))
            d.add_paragraph("  •  ".join(content["skills"]))
        elif sec == "experience" and content.get("experience"):
            section(_label(t, sec))
            for e in content["experience"]:
                p = d.add_paragraph()
                p.paragraph_format.space_before = Pt(4)
                p.add_run(f"{e.get('title') or ''} — {e.get('company') or ''}").bold = True
                meta = "  |  ".join(x for x in [e.get("location"), _dates(e)] if x)
                if meta:
                    mp = d.add_paragraph(meta)
                    mp.runs[0].italic = True
                for b in e.get("bullets") or []:
                    bullet(b)
        elif sec == "education" and content.get("education"):
            section(_label(t, sec))
            for ed in content["education"]:
                p = d.add_paragraph()
                p.add_run(ed.get("qualification") or "").bold = True
                if ed.get("institution"):
                    p.add_run(f" — {ed['institution']}")
                meta = "  |  ".join(x for x in [ed.get("grade"), _dates(ed)] if x)
                if meta:
                    d.add_paragraph(meta).runs[0].italic = True
        elif sec == "certifications" and content.get("certifications"):
            section(_label(t, sec))
            for c in content["certifications"]:
                bullet(" — ".join(x for x in [c.get("name"), c.get("issuer"), str(c.get("year") or "")] if x))
        elif sec == "additional" and content.get("additional"):
            section(_label(t, sec))
            for a in content["additional"]:
                bullet(a)
    d.add_paragraph().add_run("References available on request.").italic = True
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def letter_docx(body: str) -> bytes:
    d = Document()
    d.styles["Normal"].font.name = "Calibri"
    d.styles["Normal"].font.size = Pt(11)
    for para in body.split("\n\n"):
        d.add_paragraph(para)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()
