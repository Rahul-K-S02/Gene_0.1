import io
import base64
import re
import logging
from datetime import datetime
from typing import Dict, Any, List

from reportlab.lib.pagesizes import letter
from reportlab.lib import colors
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle,
    PageBreak, KeepTogether, HRFlowable
)
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT, TA_JUSTIFY
from reportlab.lib.units import inch

logger = logging.getLogger("generisk.report_generator")

PAGE_W, PAGE_H = letter   # 612 x 792 pt
L_MARGIN = R_MARGIN = 36
USABLE_W = PAGE_W - L_MARGIN - R_MARGIN   # 540 pt


# ─── Page-number footer ───────────────────────────────────────────────────────
def _add_footer(canvas, doc):
    canvas.saveState()
    canvas.setFont("Helvetica", 7.5)
    canvas.setFillColor(colors.HexColor("#a0aec0"))
    canvas.drawCentredString(
        PAGE_W / 2,
        20,
        f"GeneRisk Genomic Risk Intelligence — Page {doc.page}   |   Confidential – Not for clinical diagnosis"
    )
    canvas.restoreState()


# ─── Markdown → ReportLab XML ─────────────────────────────────────────────────
def _md_to_xml(text: str) -> str:
    """Convert lightweight markdown to ReportLab paragraph XML."""
    # Escape bare ampersands first (must come before inserting tags)
    text = re.sub(r"&(?![a-zA-Z]+;|#\d+;)", "&amp;", text)
    # Bold + italic
    text = re.sub(r"\*\*\*(.+?)\*\*\*", r"<b><i>\1</i></b>", text)
    text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)
    text = re.sub(r"\*(.+?)\*", r"<i>\1</i>", text)
    # Strip leading heading markers (we handle headings via section titles)
    text = re.sub(r"^#{1,6}\s+", "", text, flags=re.MULTILINE)
    return text.strip()


def _bp_category(sbp: int, dbp: int) -> str:
    if sbp < 120 and dbp < 80:
        return "Normal"
    elif sbp < 130 and dbp < 80:
        return "Elevated"
    elif sbp < 140 or dbp < 90:
        return "Stage 1 Hypertension"
    else:
        return "Stage 2 Hypertension"


# ─── Main entry ───────────────────────────────────────────────────────────────
def generate_pdf_report(
    patient_summary: Dict[str, Any],
    disease_risks: List[Dict[str, Any]],
    clinvar_findings: List[Dict[str, Any]],
    pharmgkb_alerts: List[Dict[str, Any]],
    explanation_narrative: str,
    prescriptions: List[str],
) -> str:
    """
    Generates a multi-page clinical genetic-risk PDF in-memory (io.BytesIO)
    and returns it as a Base64-encoded string.
    """
    pdf_buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        pdf_buffer,
        pagesize=letter,
        rightMargin=R_MARGIN,
        leftMargin=L_MARGIN,
        topMargin=40,
        bottomMargin=40,
    )

    # ── Styles ────────────────────────────────────────────────────────────────
    styles = getSampleStyleSheet()

    title_style = ParagraphStyle(
        "ReportTitle",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=20,
        leading=24,
        textColor=colors.HexColor("#1a365d"),
        spaceAfter=2,
    )
    subtitle_style = ParagraphStyle(
        "ReportSubtitle",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=10,
        leading=13,
        textColor=colors.HexColor("#4a5568"),
        spaceAfter=6,
    )
    h2_style = ParagraphStyle(
        "SectionH2",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=12,
        leading=15,
        textColor=colors.HexColor("#2b6cb0"),
        spaceBefore=14,
        spaceAfter=6,
    )
    body_style = ParagraphStyle(
        "ReportBody",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=9,
        leading=12,
        textColor=colors.HexColor("#2d3748"),
        alignment=TA_JUSTIFY,
        spaceAfter=4,
    )
    cell_style = ParagraphStyle(
        "CellBody",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=8.5,
        leading=11,
        textColor=colors.HexColor("#2d3748"),
        wordWrap="CJK",
    )
    cell_bold_style = ParagraphStyle(
        "CellBold",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=8.5,
        leading=11,
        textColor=colors.HexColor("#2d3748"),
        wordWrap="CJK",
    )
    bullet_style = ParagraphStyle(
        "ReportBullet",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=9,
        leading=12,
        textColor=colors.HexColor("#2d3748"),
        leftIndent=14,
        firstLineIndent=0,
        spaceAfter=3,
    )
    disclaimer_style = ParagraphStyle(
        "Disclaimer",
        parent=styles["Normal"],
        fontName="Helvetica-Oblique",
        fontSize=7.5,
        leading=10,
        textColor=colors.HexColor("#718096"),
        alignment=TA_CENTER,
        spaceAfter=0,
    )

    story = []

    # ── 1. Header ─────────────────────────────────────────────────────────────
    story.append(Paragraph("<b>GeneRisk</b> — Genomic Risk Intelligence Report", title_style))
    story.append(Paragraph(
        f"Generated on {datetime.utcnow().strftime('%B %d, %Y at %H:%M UTC')} &nbsp;|&nbsp; Confidential Clinical Genetic Profile",
        subtitle_style,
    ))
    story.append(HRFlowable(
        width="100%", thickness=1.5,
        color=colors.HexColor("#2b6cb0"),
        spaceBefore=4, spaceAfter=10,
    ))

    # ── 2. Patient Summary Table ───────────────────────────────────────────────
    sbp = int(patient_summary.get("systolic_bp", 120))
    dbp = int(patient_summary.get("diastolic_bp", 80))
    bp_category = _bp_category(sbp, dbp)
    bp_text = f"{sbp}/{dbp} mmHg — {bp_category}"

    diet_score = patient_summary.get("diet_score", "N/A")
    sleep_hrs  = patient_summary.get("sleep_hours", "N/A")

    # 4-column layout: Label | Value | Label | Value
    LW = [95, 160, 110, 175]   # col widths — sum = 540

    def _lbl(txt): return Paragraph(f"<b>{txt}</b>", cell_bold_style)
    def _val(txt): return Paragraph(str(txt), cell_style)

    pat_rows = [
        [_lbl("Age:"),           _val(f"{patient_summary.get('age', 'N/A')} years"),
         _lbl("Biological Sex:"), _val(str(patient_summary.get("sex", "N/A")).capitalize())],
        [_lbl("BMI:"),           _val(f"{patient_summary.get('bmi', 'N/A')} kg/m²"),
         _lbl("Smoking Status:"), _val(str(patient_summary.get("smoking_status", "N/A")).capitalize())],
        [_lbl("Blood Pressure:"), _val(bp_text),
         _lbl("Physical Activity:"), _val(f"{patient_summary.get('physical_activity', 'N/A')} hrs/wk")],
        [_lbl("Diet Score:"),    _val(f"{diet_score}/10 (Mediterranean)"),
         _lbl("Sleep Hours:"),   _val(f"{sleep_hrs} hrs/night")],
    ]

    p_table = Table(pat_rows, colWidths=LW, repeatRows=0)
    p_table.setStyle(TableStyle([
        ("BACKGROUND",  (0, 0), (-1, -1), colors.HexColor("#f7fafc")),
        ("BACKGROUND",  (0, 0), (0, -1),  colors.HexColor("#ebf8ff")),
        ("BACKGROUND",  (2, 0), (2, -1),  colors.HexColor("#ebf8ff")),
        ("BOX",         (0, 0), (-1, -1), 0.75, colors.HexColor("#bee3f8")),
        ("INNERGRID",   (0, 0), (-1, -1), 0.4,  colors.HexColor("#bee3f8")),
        ("VALIGN",      (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING",  (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING",(0,0), (-1, -1), 5),
        ("LEFTPADDING", (0, 0), (-1, -1), 7),
        ("RIGHTPADDING",(0, 0), (-1, -1), 7),
    ]))
    story.append(KeepTogether(p_table))
    story.append(Spacer(1, 14))

    # ── 3. Multi-Disease Risk Table ────────────────────────────────────────────
    story.append(Paragraph("1. Multi-Disease Polygenic Risk &amp; Late-Fusion Summary", h2_style))

    # Column widths (total = 540)
    RW = [148, 75, 62, 66, 120, 69]
    risk_headers = [
        Paragraph("<b>Condition / Disease</b>", cell_bold_style),
        Paragraph("<b>Combined %ile<br/><font size=6.5 color='#4a5568'>(DNA PRS)</font></b>", cell_bold_style),
        Paragraph("<b>Category</b>", cell_bold_style),
        Paragraph("<b>10-Yr Risk</b>", cell_bold_style),
        Paragraph("<b>Attribution (Gen / Life)</b>", cell_bold_style),
        Paragraph("<b>Panel SNPs</b>", cell_bold_style),
    ]
    risk_rows = [risk_headers]

    cat_colors = {
        "Low":      "#276749",
        "Average":  "#2b6cb0",
        "Elevated": "#c05621",
        "High":     "#c53030",
    }

    for i, d in enumerate(disease_risks):
        cat = d.get("risk_category", "Average")
        c_hex = cat_colors.get(cat, "#2b6cb0")
        fused_pct = d.get("fused_percentile", d.get("prs_percentile", 50.0))
        prs_pct = d.get("prs_percentile", 50.0)
        base_suffix = " <font size=6 color='#718096'>(Base)</font>" if d.get("snps_found", 0) == 0 else ""
        contrib_text = f"{d.get('genetic_contribution_pct', 50):.0f}% / {d.get('lifestyle_contribution_pct', 50):.0f}%{base_suffix}"
        risk_rows.append([
            Paragraph(f"<b>{d.get('disease_name', '')}</b>", cell_style),
            Paragraph(f"<b>{fused_pct:.0f}<super>th</super></b> <font size=7 color='#718096'>({prs_pct:.0f}<super>th</super>)</font>", cell_style),
            Paragraph(f"<font color='{c_hex}'><b>{cat}</b></font>", cell_style),
            Paragraph(f"{d.get('fused_absolute_risk_10yr', 0)*100:.1f}%", cell_style),
            Paragraph(contrib_text, cell_style),
            Paragraph(
                f"{d.get('snps_found', 0)}/{d.get('snps_total', 0)}"
                f" ({d.get('confidence_score', 1.0)*100:.0f}%)",
                cell_style,
            ),
        ])

    r_table = Table(risk_rows, colWidths=RW, repeatRows=1)
    r_table_style = TableStyle([
        # Header row
        ("BACKGROUND",   (0, 0), (-1, 0), colors.HexColor("#dbeafe")),
        ("TEXTCOLOR",    (0, 0), (-1, 0), colors.HexColor("#1e40af")),
        # Grid
        ("BOX",          (0, 0), (-1, -1), 0.75, colors.HexColor("#90cdf4")),
        ("INNERGRID",    (0, 0), (-1, -1), 0.4,  colors.HexColor("#bee3f8")),
        # Alignment
        ("ALIGN",        (1, 0), (-1, -1), "CENTER"),
        ("ALIGN",        (0, 0), (0, -1),  "LEFT"),
        ("VALIGN",       (0, 0), (-1, -1), "MIDDLE"),
        # Padding
        ("TOPPADDING",   (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING",(0, 0), (-1, -1), 5),
        ("LEFTPADDING",  (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
    ])
    # Alternating row background
    for row_idx in range(1, len(risk_rows)):
        bg_hex = "#f0f9ff" if row_idx % 2 == 1 else "#ffffff"
        r_table_style.add("BACKGROUND", (0, row_idx), (-1, row_idx), colors.HexColor(bg_hex))

    r_table.setStyle(r_table_style)
    story.append(KeepTogether(r_table))
    story.append(Spacer(1, 14))

    # ── 4. PharmGKB & ClinVar ─────────────────────────────────────────────────
    if pharmgkb_alerts or clinvar_findings:
        story.append(Paragraph("2. Pharmacogenomics (PharmGKB) &amp; ClinVar Annotations", h2_style))

        if pharmgkb_alerts:
            story.append(Paragraph("<b>Actionable Drug–Gene Interactions:</b>", body_style))
            pg_rows = [[
                Paragraph("<b>Drug</b>",           cell_bold_style),
                Paragraph("<b>Gene / rsID</b>",    cell_bold_style),
                Paragraph("<b>Phenotype</b>",      cell_bold_style),
                Paragraph("<b>Recommendation</b>", cell_bold_style),
                Paragraph("<b>Evidence</b>",       cell_bold_style),
            ]]
            for pg in pharmgkb_alerts:
                pg_rows.append([
                    Paragraph(str(pg.get("drug", "")),                   cell_style),
                    Paragraph(f"{pg.get('gene','')} ({pg.get('rsid','')})", cell_style),
                    Paragraph(f"<font color='#c53030'><b>{pg.get('phenotype_category','')}</b></font>", cell_style),
                    Paragraph(str(pg.get("clinical_recommendation", "")), cell_style),
                    Paragraph(str(pg.get("level_of_evidence", "")),       cell_style),
                ])
            pg_table = Table(pg_rows, colWidths=[80, 90, 100, 200, 70], repeatRows=1)
            pg_table.setStyle(TableStyle([
                ("BACKGROUND",   (0, 0), (-1, 0), colors.HexColor("#fff5f5")),
                ("BOX",          (0, 0), (-1, -1), 0.75, colors.HexColor("#fed7d7")),
                ("INNERGRID",    (0, 0), (-1, -1), 0.4,  colors.HexColor("#fed7d7")),
                ("VALIGN",       (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING",   (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING",(0, 0), (-1, -1), 4),
                ("LEFTPADDING",  (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                ("WORDWRAP",     (0, 0), (-1, -1), 1),
            ]))
            story.append(KeepTogether(pg_table))
            story.append(Spacer(1, 8))

        if clinvar_findings:
            story.append(Paragraph("<b>ClinVar Pathogenic / Likely Pathogenic Variants:</b>", body_style))
            cv_rows = [[
                Paragraph("<b>Gene</b>",                    cell_bold_style),
                Paragraph("<b>rsID</b>",                    cell_bold_style),
                Paragraph("<b>Phenotype</b>",               cell_bold_style),
                Paragraph("<b>Clinical Significance</b>",   cell_bold_style),
                Paragraph("<b>Accession</b>",               cell_bold_style),
            ]]
            for cv in clinvar_findings:
                cv_rows.append([
                    Paragraph(str(cv.get("gene", "")),                    cell_style),
                    Paragraph(str(cv.get("rsid", "")),                    cell_style),
                    Paragraph(str(cv.get("phenotype", "")),               cell_style),
                    Paragraph(f"<b>{cv.get('clinical_significance','')}</b>", cell_style),
                    Paragraph(str(cv.get("accession", "")),               cell_style),
                ])
            cv_table = Table(cv_rows, colWidths=[65, 80, 190, 130, 75], repeatRows=1)
            cv_table.setStyle(TableStyle([
                ("BACKGROUND",   (0, 0), (-1, 0), colors.HexColor("#ebf8ff")),
                ("BOX",          (0, 0), (-1, -1), 0.75, colors.HexColor("#90cdf4")),
                ("INNERGRID",    (0, 0), (-1, -1), 0.4,  colors.HexColor("#bee3f8")),
                ("VALIGN",       (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING",   (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING",(0, 0), (-1, -1), 4),
                ("LEFTPADDING",  (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
            ]))
            story.append(KeepTogether(cv_table))
            story.append(Spacer(1, 10))

    # ── 5. AI Narrative ───────────────────────────────────────────────────────
    story.append(Paragraph("3. Clinical Genomic Evaluation &amp; Narrative", h2_style))

    for block in explanation_narrative.split("\n\n"):
        block = block.strip()
        if not block:
            continue
        # Detect bullet blocks
        lines = block.split("\n")
        for line in lines:
            stripped = line.strip()
            if not stripped:
                continue
            # Heading lines (start with #)
            if stripped.startswith("#"):
                heading_text = re.sub(r"^#{1,6}\s+", "", stripped)
                story.append(Paragraph(f"<b>{_md_to_xml(heading_text)}</b>", body_style))
            # Bullet lines
            elif stripped.startswith(("- ", "* ", "• ")):
                bullet_text = _md_to_xml(stripped[2:])
                story.append(Paragraph(f"• {bullet_text}", bullet_style))
            # Numbered list
            elif re.match(r"^\d+\.\s", stripped):
                bullet_text = _md_to_xml(re.sub(r"^\d+\.\s+", "", stripped))
                story.append(Paragraph(f"• {bullet_text}", bullet_style))
            else:
                story.append(Paragraph(_md_to_xml(stripped), body_style))

    story.append(Spacer(1, 10))

    # ── 6. Prescriptions ──────────────────────────────────────────────────────
    story.append(Paragraph("4. Personalised Lifestyle &amp; Risk-Reduction Prescriptions", h2_style))
    for rx in prescriptions:
        rx_clean = _md_to_xml(rx.strip().lstrip("-•* "))
        if rx_clean:
            story.append(Paragraph(f"• {rx_clean}", bullet_style))

    story.append(Spacer(1, 20))
    story.append(HRFlowable(
        width="100%", thickness=0.5,
        color=colors.HexColor("#a0aec0"),
        spaceBefore=6, spaceAfter=8,
    ))
    story.append(Paragraph(
        "<b>Medical Disclaimer:</b> GeneRisk provides polygenic risk scoring and epidemiological estimates for informational, "
        "investigational, and educational purposes only. It does not provide medical diagnoses or prescribe treatment plans. "
        "Genetic risk represents statistical susceptibility, not certainty. Always consult a qualified medical professional.",
        disclaimer_style,
    ))

    # ── Build ─────────────────────────────────────────────────────────────────
    doc.build(story, onFirstPage=_add_footer, onLaterPages=_add_footer)
    pdf_buffer.seek(0)
    pdf_b64 = base64.b64encode(pdf_buffer.getvalue()).decode("utf-8")
    return pdf_b64
