
from pathlib import Path
import re

from docx import Document
from docx.shared import Inches, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

from fpdf import FPDF
from fpdf.enums import XPos, YPos

from app.guide_schemas import FunctionalGuide


# =========================================================
# DESIGN CONSTANTS
# =========================================================

DARK_GREEN = (30, 75, 68)
MID_GREEN = (55, 100, 90)
BODY_COLOR = (45, 45, 45)
MUTED_COLOR = (110, 125, 120)

TABLE_HEADER_FILL = "DCEFEA"
TABLE_BORDER_COLOR = "C8DAD5"


# =========================================================
# OUTPUT PATH
# =========================================================

def _get_output_path(project_name: str, extension: str) -> Path:
    output_dir = Path("storage/exports")
    output_dir.mkdir(parents=True, exist_ok=True)

    safe_name = "".join(
        char if char.isalnum() or char in "-_" else "_"
        for char in project_name
    )

    return output_dir / f"{safe_name}_functional_guide.{extension}"


# =========================================================
# SHARED HELPERS
# =========================================================

def _clean(value) -> str:
    """Normalize generated text and remove visible Markdown asterisks."""
    if value is None:
        return ""

    text = str(value).replace("\r\n", "\n").replace("\r", "\n")

    # Remove Markdown bold/italic markers while keeping their text.
    text = re.sub(r"\*{1,3}([^*\n]+?)\*{1,3}", r"\1", text)

    # Remove any remaining literal asterisks from generated prose.
    text = text.replace("*", "")

    # Collapse repeated horizontal whitespace and excessive blank lines.
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)

    return text.strip()


# =========================================================
# DOCX HELPERS
# =========================================================

def _add_docx_body(document, text):
    """Add a consistently formatted, justified body paragraph."""

    if not _clean(text):
        return None

    paragraph = document.add_paragraph(_clean(text))
    paragraph.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    paragraph.paragraph_format.line_spacing = 1.15
    paragraph.paragraph_format.space_after = Pt(6)
    paragraph.paragraph_format.keep_together = True

    return paragraph


def _add_docx_bullets(document, items):
    for item in items or []:
        paragraph = document.add_paragraph(style="List Bullet")
        paragraph.paragraph_format.space_after = Pt(2)
        paragraph.paragraph_format.line_spacing = 1.05
        paragraph.add_run(_clean(item))


def _add_docx_evidence(document, evidence):
    for item in evidence or []:
        paragraph = document.add_paragraph(style="List Bullet")
        paragraph.paragraph_format.space_after = Pt(2)

        paragraph.add_run(
            f"{_clean(item.file_path)} — "
            f"{_clean(item.description)} "
        )

        run = paragraph.add_run(
            f"[{_clean(item.confidence)}]"
        )
        run.italic = True
        run.font.color.rgb = RGBColor(*MUTED_COLOR)


def _set_docx_cell_shading(cell, fill):
    shading = OxmlElement("w:shd")
    shading.set(qn("w:fill"), fill)
    cell._tc.get_or_add_tcPr().append(shading)


def _set_docx_cell_border(cell, color=TABLE_BORDER_COLOR):
    tc = cell._tc
    tc_pr = tc.get_or_add_tcPr()

    borders = tc_pr.first_child_found_in("w:tcBorders")

    if borders is None:
        borders = OxmlElement("w:tcBorders")
        tc_pr.append(borders)

    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        tag = f"w:{edge}"
        element = borders.find(qn(tag))

        if element is None:
            element = OxmlElement(tag)
            borders.append(element)

        element.set(qn("w:val"), "single")
        element.set(qn("w:sz"), "5")
        element.set(qn("w:color"), color)


def _style_docx_table(table):
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.style = "Table Grid"
    table.autofit = False

    widths = [Inches(2.0), Inches(4.8)]

    for row_index, row in enumerate(table.rows):
        for index, cell in enumerate(row.cells):
            cell.width = widths[index]
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER

            _set_docx_cell_border(cell)

            if row_index == 0:
                _set_docx_cell_shading(cell, TABLE_HEADER_FILL)

            for paragraph in cell.paragraphs:
                paragraph.paragraph_format.space_before = Pt(3)
                paragraph.paragraph_format.space_after = Pt(3)
                paragraph.paragraph_format.line_spacing = 1.05

                for run in paragraph.runs:
                    run.font.name = "Arial"
                    run.font.size = Pt(9)

                    if row_index == 0:
                        run.bold = True
                        run.font.color.rgb = RGBColor(*DARK_GREEN)


def _configure_docx_styles(document):
    styles = document.styles

    normal = styles["Normal"]
    normal.font.name = "Arial"
    normal.font.size = Pt(10)
    normal.font.color.rgb = RGBColor(*BODY_COLOR)
    normal.paragraph_format.space_after = Pt(6)
    normal.paragraph_format.line_spacing = 1.15

    title = styles["Title"]
    title.font.name = "Arial"
    title.font.size = Pt(25)
    title.font.bold = True
    title.font.color.rgb = RGBColor(*DARK_GREEN)

    heading1 = styles["Heading 1"]
    heading1.font.name = "Arial"
    heading1.font.size = Pt(16)
    heading1.font.bold = True
    heading1.font.color.rgb = RGBColor(*DARK_GREEN)
    heading1.paragraph_format.space_before = Pt(15)
    heading1.paragraph_format.space_after = Pt(7)
    heading1.paragraph_format.keep_with_next = True

    heading2 = styles["Heading 2"]
    heading2.font.name = "Arial"
    heading2.font.size = Pt(12)
    heading2.font.bold = True
    heading2.font.color.rgb = RGBColor(*MID_GREEN)
    heading2.paragraph_format.space_before = Pt(9)
    heading2.paragraph_format.space_after = Pt(4)
    heading2.paragraph_format.keep_with_next = True

    heading3 = styles["Heading 3"]
    heading3.font.name = "Arial"
    heading3.font.size = Pt(10)
    heading3.font.bold = True
    heading3.font.color.rgb = RGBColor(*MID_GREEN)
    heading3.paragraph_format.space_before = Pt(6)
    heading3.paragraph_format.space_after = Pt(2)
    heading3.paragraph_format.keep_with_next = True


def _add_word_field(paragraph, field_name: str):
    """Insert a Word field such as PAGE or NUMPAGES."""
    run = paragraph.add_run()
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    instruction = OxmlElement("w:instrText")
    instruction.set(qn("xml:space"), "preserve")
    instruction.text = f" {field_name} "
    separate = OxmlElement("w:fldChar")
    separate.set(qn("w:fldCharType"), "separate")
    placeholder = OxmlElement("w:t")
    placeholder.text = "1"
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    run._r.append(begin)
    run._r.append(instruction)
    run._r.append(separate)
    run._r.append(placeholder)
    run._r.append(end)
    run.font.name = "Arial"
    run.font.size = Pt(8)
    run.font.color.rgb = RGBColor(*MUTED_COLOR)


# =========================================================
# DOCX EXPORT
# =========================================================

def build_docx_guide(
    guide_data: FunctionalGuide,
    include_technical_appendix: bool = False,
) -> Path:

    output_path = _get_output_path(
        guide_data.project_name,
        "docx",
    )

    document = Document()

    # Page layout
    section = document.sections[0]
    section.top_margin = Inches(0.75)
    section.bottom_margin = Inches(0.75)
    section.left_margin = Inches(0.85)
    section.right_margin = Inches(0.85)
    section.different_first_page_header_footer = True

    _configure_docx_styles(document)

    # Consistent running header and page-numbered footer for content pages.
    header = section.header.paragraphs[0]
    header.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    header.paragraph_format.space_after = Pt(4)
    header_run = header.add_run("FunctionAI  |  FUNCTIONAL APPLICATION GUIDE")
    header_run.font.name = "Arial"
    header_run.font.size = Pt(8)
    header_run.font.color.rgb = RGBColor(*MUTED_COLOR)

    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    footer.paragraph_format.space_before = Pt(4)
    footer_run = footer.add_run("FunctionAI  •  Page ")
    footer_run.font.name = "Arial"
    footer_run.font.size = Pt(8)
    footer_run.font.color.rgb = RGBColor(*MUTED_COLOR)
    _add_word_field(footer, "PAGE")
    footer_run = footer.add_run(" of ")
    footer_run.font.name = "Arial"
    footer_run.font.size = Pt(8)
    footer_run.font.color.rgb = RGBColor(*MUTED_COLOR)
    _add_word_field(footer, "NUMPAGES")

    # -----------------------------------------------------
    # COVER PAGE
    # -----------------------------------------------------

    title = document.add_paragraph()
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    title.paragraph_format.space_before = Pt(65)
    title.paragraph_format.space_after = Pt(12)

    title_run = title.add_run(_clean(guide_data.title))
    title_run.bold = True
    title_run.font.name = "Arial"
    title_run.font.size = Pt(25)
    title_run.font.color.rgb = RGBColor(*DARK_GREEN)

    subtitle = document.add_paragraph()
    subtitle.alignment = WD_ALIGN_PARAGRAPH.CENTER
    subtitle.paragraph_format.space_after = Pt(30)

    subtitle_run = subtitle.add_run("FUNCTIONAL APPLICATION GUIDE")
    subtitle_run.bold = True
    subtitle_run.font.size = Pt(11)
    subtitle_run.font.color.rgb = RGBColor(*MID_GREEN)

    # Metadata table
    metadata = document.add_table(rows=0, cols=2)
    metadata.alignment = WD_TABLE_ALIGNMENT.CENTER
    metadata.style = "Table Grid"
    metadata.autofit = False

    metadata_items = [
        ("Project", guide_data.project_name),
        ("Scope", guide_data.scope),
        (
            "Generated",
            guide_data.generated_at.strftime("%d %B %Y"),
        ),
    ]

    for label, value in metadata_items:
        cells = metadata.add_row().cells
        cells[0].text = _clean(label)
        cells[1].text = _clean(value)

        cells[0].width = Inches(1.5)
        cells[1].width = Inches(4.8)

        for cell in cells:
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            _set_docx_cell_border(cell)

        _set_docx_cell_shading(cells[0], TABLE_HEADER_FILL)

        for run in cells[0].paragraphs[0].runs:
            run.bold = True
            run.font.color.rgb = RGBColor(*DARK_GREEN)

        for cell in cells:
            for paragraph in cell.paragraphs:
                paragraph.paragraph_format.space_before = Pt(6)
                paragraph.paragraph_format.space_after = Pt(6)

                for run in paragraph.runs:
                    run.font.name = "Arial"
                    run.font.size = Pt(9)

    document.add_paragraph()

    intro = (
        "This guide summarizes the application's purpose and the "
        "functional behaviour identified from the available repository evidence."
    )
    _add_docx_body(document, intro)

    document.add_page_break()

    # -----------------------------------------------------
    # GUIDE CONTENTS
    # -----------------------------------------------------

    document.add_heading("Guide Contents", level=1)
    contents = [
        "1. Application Purpose",
        "2. Main Features and Modules",
        "3. User Roles and Permissions",
        "4. Application Workflows",
        "5. Business Rules and Validations",
        "6. Dependencies and Integrations",
        "7. Items Requiring Further Review",
    ]
    for entry in contents:
        paragraph = document.add_paragraph(style="List Bullet")
        paragraph.paragraph_format.space_after = Pt(7)
        paragraph.add_run(entry)
    if include_technical_appendix:
        paragraph = document.add_paragraph(style="List Bullet")
        paragraph.paragraph_format.space_after = Pt(7)
        paragraph.add_run("Technical Appendix")

    document.add_page_break()

    # -----------------------------------------------------
    # 1. APPLICATION PURPOSE
    # -----------------------------------------------------

    document.add_heading("1. Application Purpose", level=1)
    _add_docx_body(document, guide_data.overview)

    if guide_data.intended_users:
        document.add_heading("Intended Users", level=2)
        _add_docx_bullets(document, guide_data.intended_users)

    # -----------------------------------------------------
    # 2. MAIN FEATURES
    # -----------------------------------------------------

    document.add_heading("2. Main Features and Modules", level=1)

    if guide_data.modules:
        table = document.add_table(rows=1, cols=2)
        table.rows[0].cells[0].text = "Feature / Module"
        table.rows[0].cells[1].text = "Business Purpose"

        for module in guide_data.modules:
            cells = table.add_row().cells
            cells[0].text = _clean(module.name)
            cells[1].text = _clean(module.responsibility)

        _style_docx_table(table)

    else:
        _add_docx_body(
            document,
            "No distinct features or modules were identified "
            "from the available repository information.",
        )

    # -----------------------------------------------------
    # 3. USER ROLES
    # -----------------------------------------------------

    document.add_heading("3. User Roles and Permissions", level=1)

    if guide_data.roles_and_permissions:
        for role in guide_data.roles_and_permissions:
            document.add_heading(_clean(role.role), level=2)

            if role.permissions:
                _add_docx_body(
                    document,
                    "Actions this role can perform:",
                )
                _add_docx_bullets(document, role.permissions)

            if role.restrictions:
                _add_docx_body(document, "Restrictions:")
                _add_docx_bullets(document, role.restrictions)

    else:
        _add_docx_body(
            document,
            "User roles and permission rules were not identified "
            "in the available application information.",
        )

    # -----------------------------------------------------
    # 4. APPLICATION WORKFLOWS
    # -----------------------------------------------------

    document.add_heading("4. Application Workflows", level=1)

    if guide_data.workflows:
        for workflow in guide_data.workflows:
            document.add_heading(_clean(workflow.name), level=2)

            _add_docx_body(document, workflow.purpose)

            for step in workflow.steps:
                paragraph = document.add_paragraph(style="List Number")
                paragraph.paragraph_format.space_after = Pt(3)
                paragraph.paragraph_format.line_spacing = 1.05
                paragraph.add_run(_clean(step.description))

    else:
        _add_docx_body(
            document,
            "No complete workflows could be identified "
            "from the available application information.",
        )

    # -----------------------------------------------------
    # 5. BUSINESS RULES
    # -----------------------------------------------------

    document.add_heading(
        "5. Business Rules and Validations",
        level=1,
    )

    if guide_data.business_rules:
        for rule in guide_data.business_rules:
            document.add_heading(_clean(rule.category), level=2)
            _add_docx_body(document, rule.rule)

    else:
        _add_docx_body(
            document,
            "No specific business rules or validations "
            "were identified.",
        )

    # -----------------------------------------------------
    # 6. DEPENDENCIES
    # -----------------------------------------------------

    document.add_heading(
        "6. Dependencies and Integrations",
        level=1,
    )

    if guide_data.dependencies_and_integrations:
        for dependency in guide_data.dependencies_and_integrations:
            document.add_heading(_clean(dependency.name), level=2)
            _add_docx_body(document, dependency.relationship)

    else:
        _add_docx_body(
            document,
            "No external integrations or cross-module dependencies "
            "were identified in the available information.",
        )

    # -----------------------------------------------------
    # 7. ITEMS REQUIRING REVIEW
    # -----------------------------------------------------

    if guide_data.developer_validation_notes:
        document.add_heading(
            "7. Items Requiring Further Review",
            level=1,
        )

        _add_docx_bullets(
            document,
            guide_data.developer_validation_notes,
        )

    # -----------------------------------------------------
    # OPTIONAL TECHNICAL APPENDIX
    # -----------------------------------------------------

    if include_technical_appendix:
        document.add_page_break()

        document.add_heading("Technical Appendix", level=1)

        if guide_data.repository_url:
            _add_docx_body(
                document,
                f"Repository: {guide_data.repository_url}",
            )

        if guide_data.commit_sha:
            _add_docx_body(
                document,
                f"Repository Revision: {guide_data.commit_sha}",
            )

        document.add_heading("Module Evidence", level=2)

        for module in guide_data.modules:
            document.add_heading(_clean(module.name), level=3)
            _add_docx_evidence(document, module.evidence)

        document.add_heading("Workflow Evidence", level=2)

        for workflow in guide_data.workflows:
            document.add_heading(_clean(workflow.name), level=3)

            for step in workflow.steps:
                _add_docx_body(document, step.description)
                _add_docx_evidence(document, step.evidence)

        document.add_heading("Business Rule Evidence", level=2)

        for rule in guide_data.business_rules:
            document.add_heading(_clean(rule.category), level=3)
            _add_docx_body(document, rule.rule)
            _add_docx_evidence(document, rule.evidence)

        document.add_heading("Dependency Evidence", level=2)

        for dependency in guide_data.dependencies_and_integrations:
            document.add_heading(_clean(dependency.name), level=3)
            _add_docx_evidence(document, dependency.evidence)

        document.add_heading("Implementation Traceability", level=2)

        for item in guide_data.traceability:
            document.add_heading(_clean(item.component), level=3)
            _add_docx_body(document, item.explanation)
            _add_docx_evidence(document, item.evidence)

    # Keep the cover page uncluttered; the first-page footer is intentionally blank.
    document.save(output_path)

    return output_path


# =========================================================
# PDF FONT
# =========================================================

def _find_unicode_font():
    candidates = [
        Path("storage/fonts/DejaVuSans.ttf"),
        Path("C:/Windows/Fonts/arial.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
    ]

    for candidate in candidates:
        if candidate.exists():
            return candidate

    return None


# =========================================================
# PDF CLASS
# =========================================================

class GuidePDF(FPDF):

    def header(self):
        if self.page_no() == 1:
            return

        self.set_font("GuideFont", size=8)
        self.set_text_color(90, 110, 105)

        self.cell(
            0,
            7,
            "FunctionAI | Functional Application Guide",
            new_x=XPos.LMARGIN,
            new_y=YPos.NEXT,
        )

        self.set_draw_color(200, 215, 210)
        self.line(
            self.l_margin,
            self.get_y(),
            self.w - self.r_margin,
            self.get_y(),
        )

        self.ln(5)

    def footer(self):
        self.set_y(-15)
        self.set_font("GuideFont", size=8)
        self.set_text_color(120, 120, 120)

        self.cell(
            0,
            8,
            f"Page {self.page_no()} of {{nb}}",
            align="C",
        )

    def heading(self, text, level=1):
        self.ln(2)

        if level == 1:
            self.set_font("GuideFont", size=15)
            self.set_text_color(*DARK_GREEN)

        elif level == 2:
            self.set_font("GuideFont", size=12)
            self.set_text_color(*MID_GREEN)

        else:
            self.set_font("GuideFont", size=10)
            self.set_text_color(60, 80, 75)

        self.multi_cell(
            0,
            8 if level == 1 else 7,
            _clean(text),
            new_x=XPos.LMARGIN,
            new_y=YPos.NEXT,
        )

        if level == 1:
            y = self.get_y()
            self.set_draw_color(210, 225, 220)
            self.line(
                self.l_margin,
                y,
                self.w - self.r_margin,
                y,
            )
            self.ln(2)
        else:
            self.ln(0.5)

        self.set_text_color(*BODY_COLOR)
        self.set_font("GuideFont", size=10)

    def paragraph(self, text, align="J"):
        if not text:
            return

        self.set_font("GuideFont", size=10)
        self.set_text_color(*BODY_COLOR)

        self.multi_cell(
            0,
            6,
            _clean(text),
            align=align,
            new_x=XPos.LMARGIN,
            new_y=YPos.NEXT,
        )

        self.ln(1)

    def bullet(self, text):
        self.set_font("GuideFont", size=10)
        self.set_text_color(*BODY_COLOR)

        self.multi_cell(
            0,
            6,
            "- " + _clean(text),
            new_x=XPos.LMARGIN,
            new_y=YPos.NEXT,
        )

        self.ln(0.5)

    def metadata_row(self, label, value):
        self.set_font("GuideFont", size=9)
        self.set_text_color(*DARK_GREEN)

        self.cell(
            35,
            8,
            _clean(label),
        )

        self.set_text_color(*BODY_COLOR)

        self.multi_cell(
            0,
            8,
            _clean(value),
            new_x=XPos.LMARGIN,
            new_y=YPos.NEXT,
        )


# =========================================================
# PDF EXPORT
# =========================================================

def build_pdf_guide(
    guide_data: FunctionalGuide,
    include_technical_appendix: bool = False,
) -> Path:

    output_path = _get_output_path(
        guide_data.project_name,
        "pdf",
    )

    font_path = _find_unicode_font()

    if font_path is None:
        raise RuntimeError(
            "Unicode font not found. Add DejaVuSans.ttf to "
            "storage/fonts/DejaVuSans.ttf"
        )

    pdf = GuidePDF()
    pdf.alias_nb_pages()
    pdf.set_auto_page_break(
        auto=True,
        margin=20,
    )

    pdf.set_margins(20, 18, 20)

    pdf.add_font(
        "GuideFont",
        fname=str(font_path),
    )

    pdf.add_page()

    # -----------------------------------------------------
    # COVER PAGE
    # -----------------------------------------------------

    pdf.ln(35)

    pdf.set_font("GuideFont", size=21)
    pdf.set_text_color(*DARK_GREEN)

    pdf.multi_cell(
        0,
        12,
        _clean(guide_data.title),
        new_x=XPos.LMARGIN,
        new_y=YPos.NEXT,
        align="C",
    )

    pdf.ln(3)

    pdf.set_font("GuideFont", size=10)
    pdf.set_text_color(*MID_GREEN)

    pdf.cell(
        0,
        8,
        "FUNCTIONAL APPLICATION GUIDE",
        new_x=XPos.LMARGIN,
        new_y=YPos.NEXT,
        align="C",
    )

    pdf.ln(15)

    # Metadata separator
    pdf.set_draw_color(200, 220, 214)
    pdf.line(
        pdf.l_margin,
        pdf.get_y(),
        pdf.w - pdf.r_margin,
        pdf.get_y(),
    )

    pdf.ln(7)

    pdf.metadata_row("Project", guide_data.project_name)
    pdf.metadata_row("Scope", guide_data.scope)

    pdf.metadata_row(
        "Generated",
        guide_data.generated_at.strftime("%d %B %Y"),
    )

    pdf.ln(8)

    pdf.paragraph(
        "This guide summarizes the application's purpose and the "
        "functional behaviour identified from the available repository evidence."
    )

    pdf.add_page()

    # -----------------------------------------------------
    # GUIDE CONTENTS
    # -----------------------------------------------------

    pdf.heading("Guide Contents")
    contents = [
        "1. Application Purpose",
        "2. Main Features and Modules",
        "3. User Roles and Permissions",
        "4. Application Workflows",
        "5. Business Rules and Validations",
        "6. Dependencies and Integrations",
        "7. Items Requiring Further Review",
    ]
    for entry in contents:
        pdf.bullet(entry)
    if include_technical_appendix:
        pdf.bullet("Technical Appendix")

    pdf.add_page()

    # -----------------------------------------------------
    # 1. APPLICATION PURPOSE
    # -----------------------------------------------------

    pdf.heading("1. Application Purpose")
    pdf.paragraph(guide_data.overview)

    if guide_data.intended_users:
        pdf.heading("Intended Users", 2)

        for user in guide_data.intended_users:
            pdf.bullet(user)

    # -----------------------------------------------------
    # 2. MAIN FEATURES
    # -----------------------------------------------------

    pdf.heading("2. Main Features and Modules")

    if guide_data.modules:
        for module in guide_data.modules:
            pdf.heading(module.name, 2)
            pdf.paragraph(module.responsibility)

    else:
        pdf.paragraph(
            "No distinct features or modules were identified "
            "from the available repository information."
        )

    # -----------------------------------------------------
    # 3. USER ROLES
    # -----------------------------------------------------

    pdf.heading("3. User Roles and Permissions")

    if guide_data.roles_and_permissions:
        for role in guide_data.roles_and_permissions:
            pdf.heading(role.role, 2)

            if role.permissions:
                pdf.paragraph(
                    "Actions this role can perform:",
                    align="L",
                )

                for permission in role.permissions:
                    pdf.bullet(permission)

            if role.restrictions:
                pdf.paragraph("Restrictions:", align="L")

                for restriction in role.restrictions:
                    pdf.bullet(restriction)

    else:
        pdf.paragraph(
            "User roles and permission rules were not identified "
            "in the available application information."
        )

    # -----------------------------------------------------
    # 4. APPLICATION WORKFLOWS
    # -----------------------------------------------------

    pdf.heading("4. Application Workflows")

    if guide_data.workflows:
        for workflow in guide_data.workflows:
            pdf.heading(workflow.name, 2)
            pdf.paragraph(workflow.purpose)

            for index, step in enumerate(
                workflow.steps,
                start=1,
            ):
                pdf.paragraph(
                    f"{index}. {step.description}",
                    align="L",
                )

    else:
        pdf.paragraph(
            "No complete workflows could be identified "
            "from the available application information."
        )

    # -----------------------------------------------------
    # 5. BUSINESS RULES
    # -----------------------------------------------------

    pdf.heading("5. Business Rules and Validations")

    if guide_data.business_rules:
        for rule in guide_data.business_rules:
            pdf.heading(rule.category, 2)
            pdf.paragraph(rule.rule)

    else:
        pdf.paragraph(
            "No specific business rules or validations "
            "were identified."
        )

    # -----------------------------------------------------
    # 6. DEPENDENCIES AND INTEGRATIONS
    # -----------------------------------------------------

    pdf.heading("6. Dependencies and Integrations")

    if guide_data.dependencies_and_integrations:
        for dependency in guide_data.dependencies_and_integrations:
            pdf.heading(dependency.name, 2)
            pdf.paragraph(dependency.relationship)

    else:
        pdf.paragraph(
            "No external integrations or cross-module dependencies "
            "were identified in the available information."
        )

    # -----------------------------------------------------
    # 7. ITEMS REQUIRING REVIEW
    # -----------------------------------------------------

    if guide_data.developer_validation_notes:
        pdf.heading("7. Items Requiring Further Review")

        for note in guide_data.developer_validation_notes:
            pdf.bullet(note)

    # -----------------------------------------------------
    # OPTIONAL TECHNICAL APPENDIX
    # -----------------------------------------------------

    if include_technical_appendix:
        pdf.add_page()
        pdf.heading("Technical Appendix")

        if guide_data.repository_url:
            pdf.paragraph(
                f"Repository: {guide_data.repository_url}",
                align="L",
            )

        if guide_data.commit_sha:
            pdf.paragraph(
                f"Repository Revision: {guide_data.commit_sha}",
                align="L",
            )

        pdf.heading("Module Evidence", 2)

        for module in guide_data.modules:
            pdf.heading(module.name, 3)

            for item in module.evidence or []:
                pdf.bullet(
                    f"{_clean(item.file_path)} — "
                    f"{_clean(item.description)} "
                    f"[{_clean(item.confidence)}]"
                )

        pdf.heading("Workflow Evidence", 2)

        for workflow in guide_data.workflows:
            pdf.heading(workflow.name, 3)

            for step in workflow.steps:
                pdf.paragraph(step.description)

                for item in step.evidence or []:
                    pdf.bullet(
                        f"{_clean(item.file_path)} — "
                        f"{_clean(item.description)} "
                        f"[{_clean(item.confidence)}]"
                    )

        pdf.heading("Business Rule Evidence", 2)

        for rule in guide_data.business_rules:
            pdf.heading(rule.category, 3)
            pdf.paragraph(rule.rule)

            for item in rule.evidence or []:
                pdf.bullet(
                    f"{_clean(item.file_path)} — "
                    f"{_clean(item.description)} "
                    f"[{_clean(item.confidence)}]"
                )

        pdf.heading("Dependency Evidence", 2)

        for dependency in guide_data.dependencies_and_integrations:
            pdf.heading(dependency.name, 3)

            for item in dependency.evidence or []:
                pdf.bullet(
                    f"{_clean(item.file_path)} — "
                    f"{_clean(item.description)} "
                    f"[{_clean(item.confidence)}]"
                )

        pdf.heading("Implementation Traceability", 2)

        for item in guide_data.traceability:
            pdf.heading(item.component, 3)
            pdf.paragraph(item.explanation)

            for evidence in item.evidence or []:
                pdf.bullet(
                    f"{_clean(evidence.file_path)} — "
                    f"{_clean(evidence.description)} "
                    f"[{_clean(evidence.confidence)}]"
                )

    pdf.output(str(output_path))

    return output_path
