"""
Report Layout Engine.
Re-usable components for the Alpha Report V2.
"""
from datetime import datetime
from reportlab.platypus import Table, TableStyle, Paragraph, Spacer
from reportlab.lib.units import inch
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4

from invcopilot.reports.theme import (
    COLOR_PRIMARY, COLOR_TEXT, COLOR_MUTED, COLOR_BG_CARD, COLOR_BORDER, 
    get_report_stylesheet
)

styles = get_report_stylesheet()

def draw_header_footer(canvas, doc, title_suffix=""):
    """Draws Header and Footer on every page."""
    canvas.saveState()
    width, height = A4
    
    # --- Header ---
    # Top Band
    canvas.setFillColor(COLOR_PRIMARY)
    canvas.rect(0, height - 0.75*inch, width, 0.75*inch, fill=1, stroke=0)
    
    # Title
    canvas.setFont('Helvetica-Bold', 14)
    canvas.setFillColor(colors.white)
    canvas.drawString(0.5*inch, height - 0.5*inch, "Alpha Portfolio Report")
    
    # As Of / Run Info (Right)
    # We cheat a bit and use a global or passed context if possible, 
    # but for simple callback, we'll use current date or passed param if closure?
    # ReportLab callbacks are tricky with args. We'll stick to a generic header date 
    # and rely on the body for specific run info.
    canvas.setFont('Helvetica', 9)
    date_str = datetime.now().strftime("%Y-%m-%d %H:%M UTC")
    canvas.drawRightString(width - 0.5*inch, height - 0.5*inch, f"Generated: {date_str}")
    
    # --- Footer ---
    canvas.setLineWidth(0.5)
    canvas.setStrokeColor(COLOR_BORDER)
    canvas.line(0.5*inch, 0.75*inch, width - 0.5*inch, 0.75*inch)
    
    canvas.setFont('Helvetica', 8)
    canvas.setFillColor(COLOR_MUTED)
    canvas.drawString(0.5*inch, 0.5*inch, "Investment Copilot | Systematic Alpha Selector")
    
    page_num = canvas.getPageNumber()
    canvas.drawRightString(width - 0.5*inch, 0.5*inch, f"Page {page_num}")
    
    canvas.restoreState()

def create_card(data_list, col_widths=[1.5*inch, 1.5*inch]):
    """
    Creates a simple data card (Table) with background.
    data_list: list of (Label, Value) tuples.
    """
    data_rows = []
    for label, val in data_list:
        data_rows.append([
            Paragraph(label, styles["CardTitle"]),
            Paragraph(str(val), styles["CardValue"])
        ])
    
    t = Table(data_rows, colWidths=col_widths)
    t.setStyle(TableStyle([
        ('VALIGN', (0,0), (-1,-1), 'TOP'),
        ('BACKGROUND', (0,0), (-1,-1), COLOR_BG_CARD),
        ('LEFTPADDING', (0,0), (-1,-1), 8),
        ('RIGHTPADDING', (0,0), (-1,-1), 8),
        ('TOPPADDING', (0,0), (-1,-1), 4),
        ('BOTTOMPADDING', (0,0), (-1,-1), 4),
        ('BOX', (0,0), (-1,-1), 0.5, COLOR_BORDER),
        # Inner grid? No, just clean rows
    ]))
    return t

def styled_table(df, col_widths, col_aligns=None, precision=2):
    """
    Generates a ReportLab Table from a DataFrame with standard styling.
    col_aligns: list of 'LEFT', 'RIGHT', 'CENTER'. Defaults to RIGHT for params.
    """
    if df.empty:
        return Paragraph("No Data Available", styles["Normal"])
    
    # Headers
    headers = [Paragraph(c, styles["TableHeader"]) for c in df.columns]
    
    # Data
    data = []
    # Convert DF to list of lists with formatted strings if needed, 
    # but assuming caller handles formatting or we pass strings.
    # We will assume caller passed formatted strings for simplicity 
    # or simple types we convert to str.
    
    for _, row in df.iterrows():
        row_data = []
        for item in row:
            if isinstance(item, (int, float)):
                item = f"{item:.{precision}f}"
            row_data.append(str(item))
        data.append(row_data)
        
    t_data = [headers] + data
    
    t = Table(t_data, colWidths=col_widths)
    
    # Default aligns
    if not col_aligns:
        # Default all right except first?
        col_aligns = ['LEFT'] + ['RIGHT'] * (len(df.columns) - 1)
        
    table_styles = [
        ('BACKGROUND', (0, 0), (-1, 0), COLOR_PRIMARY),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('ALIGN', (0, 0), (-1, 0), 'CENTER'),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, -1), 8),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
        ('TOPPADDING', (0, 0), (-1, -1), 6),
        ('GRID', (0, 0), (-1, -1), 0.5, COLOR_BORDER),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor("#fafafa")]),
    ]
    
    # Apply column alignments
    for i, align in enumerate(col_aligns):
        table_styles.append(('ALIGN', (i, 1), (i, -1), align))
        
    t.setStyle(TableStyle(table_styles))
    return t
