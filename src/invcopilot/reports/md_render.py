"""
Markdown to ReportLab Converter.
Parses basic Markdown syntax into ReportLab Flowables.
"""
import re
from typing import List, Any
from reportlab.platypus import Paragraph, Spacer, ListFlowable, ListItem
from reportlab.lib.styles import StyleSheet1
from reportlab.lib import colors

from invcopilot.logging import get_logger

logger = get_logger(__name__)

def parse_markdown(text: str, styles: StyleSheet1) -> List[Any]:
    """
    Parses a markdown string and returns a list of ReportLab flowables.
    Supported:
    - Headers (#, ##, ###)
    - Bullets (-)
    - Bold (**text**)
    - Simple paragraphs
    """
    flowables = []
    
    # Pre-process text: split by lines
    lines = text.split('\n')
    
    current_list_items = []
    
    def flush_list():
        if current_list_items:
            # Create a ListFlowable
            tlist = ListFlowable(
                list(current_list_items), # Pass copy!
                bulletType='bullet',
                start='circle',
                leftIndent=12,
                spaceBefore=2,
                spaceAfter=2
            )
            flowables.append(tlist)
            current_list_items.clear()

    for line in lines:
        line = line.strip()
        if not line:
            flush_list()
            # Add small spacer? Or just ignore empty lines
            continue
            
        # Bold formatting
        # Regex to replace **text** with <b>text</b>
        # Note: ReportLab uses XML-like tags for inline styles
        line_fmt = re.sub(r'\*\*(.*?)\*\*', r'<b>\1</b>', line)
        
        # Headers
        if line.startswith('# '):
            flush_list()
            flowables.append(Paragraph(line_fmt[2:], styles['ReportTitle']))
        
        elif line.startswith('## '):
            flush_list()
            flowables.append(Paragraph(line_fmt[3:], styles['SectionHeader']))
            
        elif line.startswith('### '):
            flush_list()
            flowables.append(Paragraph(line_fmt[4:], styles['SubHeader']))
            
        # Bullets
        elif line.startswith('- ') or line.startswith('* '):
            # Add to current list
            # List item content
            content = line_fmt[2:]
            
            # Sub-parsing for bold? (Already done above)
            
            p = Paragraph(content, styles['Normal'])
            current_list_items.append(ListItem(p))
            
        # Normal Text
        else:
            flush_list()
            flowables.append(Paragraph(line_fmt, styles['Normal']))
            flowables.append(Spacer(1, 4))
            
    # Final flush
    flush_list()
    
    return flowables

def parse_markdown_with_tables(text: str, styles: StyleSheet1) -> List[Any]:
    """
    Parses markdown string including tables.
    Returns list of Flowables.
    """
    from reportlab.lib import colors
    from invcopilot.reports.layout import styled_table
    import pandas as pd
    
    flowables = []
    lines = text.split('\n')
    
    current_list_items = []
    
    def flush_list():
        if current_list_items:
            # Create a ListFlowable
            tlist = ListFlowable(
                list(current_list_items),
                bulletType='bullet',
                start='circle',
                leftIndent=12,
                spaceBefore=2,
                spaceAfter=2
            )
            flowables.append(tlist)
            current_list_items.clear()

    i = 0
    while i < len(lines):
        line = lines[i].strip()
        
        # Check for Table Start
        # Heuristic: line contains "|" and next line contains "|-" or "| -"
        is_table = False
        if "|" in line and i + 1 < len(lines):
            next_line = lines[i+1].strip()
            if "|" in next_line and ("-" in next_line):
                is_table = True
        
        if is_table:
            flush_list()
            # Parse Table
            # 1. Header
            header_row = [c.strip() for c in line.strip('|').split('|')]
            
            # 2. Skip separator
            i += 1 
            
            # 3. Parse Body
            body_rows = []
            i += 1
            while i < len(lines):
                tbl_line = lines[i].strip()
                if not tbl_line or "|" not in tbl_line:
                    break
                row = [c.strip() for c in tbl_line.strip('|').split('|')]
                # Normalize length
                if len(row) != len(header_row):
                     # Simple fix: pad or truncate
                     if len(row) < len(header_row):
                         row += [""] * (len(header_row) - len(row))
                     else:
                         row = row[:len(header_row)]
                body_rows.append(row)
                i += 1
            
            # Create DataFrame for styling
            if body_rows:
                df = pd.DataFrame(body_rows, columns=header_row)
                # Estimate widths: split page width
                # A4 width ~ 8.2inch. Margin 1 inch total. Usable 7.
                # Just divide equally for now
                import reportlab.lib.units as units
                col_w = (7.2 * units.inch) / len(header_row)
                col_widths = [col_w] * len(header_row)
                
                t_flow = styled_table(df, col_widths)
                flowables.append(t_flow)
                flowables.append(Spacer(1, 6))
            
            # Continue main loop (i is already at next non-table line)
            continue
            
        # Normal MD parsing (simplified from original function)
        if not line:
            flush_list()
            i += 1
            continue
            
        # Bold formatting
        line_fmt = re.sub(r'\*\*(.*?)\*\*', r'<b>\1</b>', line)
        
        # Headers
        if line.startswith('# '):
            flush_list()
            flowables.append(Paragraph(line_fmt[2:], styles['ReportTitle']))
        
        elif line.startswith('## '):
            flush_list()
            flowables.append(Paragraph(line_fmt[3:], styles['SectionHeader']))
            
        elif line.startswith('### '):
            flush_list()
            flowables.append(Paragraph(line_fmt[4:], styles['SubHeader']))
            
        # Bullets
        elif line.startswith('- ') or line.startswith('* '):
            content = line_fmt[2:]
            p = Paragraph(content, styles['Normal'])
            current_list_items.append(ListItem(p))
            
        # Normal Text
        else:
            flush_list()
            flowables.append(Paragraph(line_fmt, styles['Normal']))
            flowables.append(Spacer(1, 4))
            
        i += 1
            
    # Final flush
    flush_list()
    
    return flowables

# Alias for compatibility if needed, or update consumers
parse_markdown = parse_markdown_with_tables
