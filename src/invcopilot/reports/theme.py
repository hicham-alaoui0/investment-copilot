"""
PDF Report Theme Definitions.
Consistent styling for ReportLab reports.
"""
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.enums import TA_LEFT, TA_CENTER, TA_RIGHT, TA_JUSTIFY
from reportlab.lib.units import inch

# --- Colors ---
COLOR_BG_CARD = colors.HexColor("#F4F6F8")
COLOR_BORDER = colors.HexColor("#D8DEE4")
COLOR_TEXT = colors.HexColor("#0B1220")
COLOR_MUTED = colors.HexColor("#5B6572")
COLOR_PRIMARY = colors.HexColor("#0e1117") # Dark
COLOR_ACCENT = colors.HexColor("#ff4b4b")  # Streamlit Red

# --- Helpers ---
def fmt_pct(x):
    """Formats float as percentage string."""
    if x is None:
        return "N/A"
    try:
        if abs(x) < 0.000001: return "0.0%" # True zero
        return f"{x*100:.2f}%"
    except:
        return "N/A"

def fmt_num(x):
    """Formats float as comma-separated number."""
    if x is None:
        return "N/A"
    try:
        return f"{x:,.2f}"
    except:
        return "N/A"

def fmt_score(x):
    """Formats score (0-100 or 0-1)."""
    if x is None: 
        return "N/A"
    try:
        return f"{x:.2f}"
    except:
        return "N/A"

# --- Styles ---
def get_report_stylesheet():
    """Returns a stylesheet with custom styles."""
    styles = getSampleStyleSheet()
    
    # Base modifications
    styles["Normal"].fontSize = 10
    styles["Normal"].leading = 13
    styles["Normal"].textColor = COLOR_TEXT
    styles["Normal"].fontName = "Helvetica"
    
    # Title (H1)
    styles.add(ParagraphStyle(
        name="ReportTitle",
        parent=styles["Heading1"],
        fontSize=18,
        leading=22,
        spaceAfter=6,
        textColor=COLOR_PRIMARY,
        fontName="Helvetica-Bold",
        alignment=TA_LEFT
    ))

    # Section Header (H2)
    styles.add(ParagraphStyle(
        name="SectionHeader",
        parent=styles["Heading2"],
        fontSize=14,
        leading=18,
        spaceBefore=12,
        spaceAfter=8,
        textColor=COLOR_PRIMARY,
        fontName="Helvetica-Bold",
        borderPadding=0
    ))
    
    # Sub Header (H3)
    styles.add(ParagraphStyle(
        name="SubHeader",
        parent=styles["Heading3"],
        fontSize=11,
        leading=14,
        spaceBefore=8,
        spaceAfter=4,
        textColor=COLOR_TEXT,
        fontName="Helvetica-Bold"
    ))
    
    # Card styles
    styles.add(ParagraphStyle(
        name="CardTitle",
        parent=styles["Normal"],
        fontSize=8,
        leading=10,
        textColor=COLOR_MUTED,
        fontName="Helvetica",
        alignment=TA_LEFT
    ))
    
    styles.add(ParagraphStyle(
        name="CardValue",
        parent=styles["Normal"],
        fontSize=11,
        leading=13,
        textColor=COLOR_TEXT,
        fontName="Helvetica-Bold",
        alignment=TA_LEFT
    ))

    # Table Header
    styles.add(ParagraphStyle(
        name="TableHeader",
        parent=styles["Normal"],
        fontSize=8,
        textColor=colors.whitesmoke,
        fontName="Helvetica-Bold",
        alignment=TA_CENTER
    ))
    
    # Tiny Muted Text
    styles.add(ParagraphStyle(name="Muted", parent=styles["Normal"], fontSize=8, textColor=COLOR_MUTED))
    
    return styles

