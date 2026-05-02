"""
PDF Report Generator V2 (Tear Sheet).
Professional layout engine for Alpha Portfolio.
"""
import io
import pandas as pd
from datetime import datetime
from reportlab.lib.pagesizes import A4
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Image, PageBreak, Frame, PageTemplate
)
from reportlab.lib import colors
from reportlab.lib.units import inch

from invcopilot.logging import get_logger
from invcopilot.reports.theme import (
    get_report_stylesheet, COLOR_PRIMARY, COLOR_TEXT, COLOR_MUTED, 
    fmt_pct, fmt_num, fmt_score
)
from invcopilot.reports.layout import draw_header_footer, create_card, styled_table
from invcopilot.reports.charts import chart_weights_top10, chart_sector_alloc, chart_factor_weights
from invcopilot.reports.md_render import parse_markdown
from invcopilot.alpha.explain_grounded import explain_selection_grounded
from invcopilot.alpha.evidence_pack import build_evidence_pack

logger = get_logger(__name__)

class AlphaReportGenerator:
    """Generates the Alpha Portfolio PDF (Tear Sheet)."""
    
    def __init__(self):
        self.styles = get_report_stylesheet()
    
    def generate(self, run_id: str, df: pd.DataFrame, meta: dict) -> bytes:
        """
        Main entry point.
        Args:
            run_id: Alpha run ID.
            df: Selected portfolio DataFrame.
            meta: Run metadata.
        Returns:
            PDF bytes.
        """
        buffer = io.BytesIO()
        
        # Doc Setup
        doc = SimpleDocTemplate(
            buffer,
            pagesize=A4, 
            rightMargin=0.5*inch,
            leftMargin=0.5*inch,
            topMargin=0.85*inch, # Space for header
            bottomMargin=0.85*inch # Space for footer
        )
        
        elements = []
        
        # --- Context ---
        try:
            # We fetch evidence pack for trusted metrics (Concentration, HHI)
            pack = build_evidence_pack(run_id, top_k=len(df))
        except Exception as e:
            logger.warn(f"Evidence pack build failed: {e}")
            pack = {}
            
        # Explanation (Cached only for speed)
        expl_res = explain_selection_grounded(run_id, only_from_cache=True)
        explanation_md = expl_res.get("explanation_md", "") if expl_res.get("ok") else ""
        
        # --- PAGE 1: EXECUTIVE SUMMARY ---
        
        # A. Summary Cards
        # 1. Run Info
        as_of = meta.get("params", {}).get("as_of", str(datetime.now().date()))
        univ_size = meta.get("universe_size", "N/A")
        
        settings = meta.get("params", {})
        method = settings.get("method", "Unknown").replace("_", " ").title()
        
        card1 = create_card([
            ("AS OF DATE", as_of),
            ("UNIVERSE", str(univ_size)),
            ("METHOD", method)
        ], col_widths=[1.6*inch, 1.8*inch])
        
        # 2. Key Stats (Concentration)
        summ = pack.get("portfolio_summary", {})
        conc = summ.get("concentration", {})
        
        # Trust Logic: Handle N/A
        top1 = fmt_pct(conc.get("top1_pct", 0)/100.0) if conc.get("top1_pct") else "N/A"
        hhi = fmt_num(conc.get("hhi", 0)) if conc.get("hhi") else "N/A"
        
        card2 = create_card([
            ("TOP 1% / 5%", f"{top1} / {fmt_pct(conc.get('top5_pct', 0)/100.0) if conc.get('top5_pct') else 'N/A'}"),
            ("HHI SCORE", hhi),
            ("POSITIONS", str(len(df)))
        ], col_widths=[1.6*inch, 1.8*inch])
        
        # Layout Cards: Side by Side using a Table (invisible)
        from reportlab.platypus import Table, TableStyle
        cards_table = Table([[card1, Spacer(0.2*inch, 0), card2]], colWidths=[3.5*inch, 0.2*inch, 3.5*inch])
        cards_table.setStyle(TableStyle([('VALIGN', (0,0), (-1,-1), 'TOP')]))
        
        elements.append(Paragraph(f"Executive Summary", self.styles["SectionHeader"]))
        elements.append(cards_table)
        elements.append(Spacer(1, 0.2*inch))
        
        # B. Charts Row
        # Factor Chart (Small)
        factor_map = settings.get("factor_weights", {})
        chart_factors_path = chart_factor_weights(factor_map, run_id)
        
        # Weights Chart
        chart_weights_path = chart_weights_top10(df, run_id)
        
        # Sector Chart
        chart_sector_path = chart_sector_alloc(df, run_id)
        
        charts_row = []
        if chart_weights_path:
            charts_row.append(Image(chart_weights_path, width=3.4*inch, height=2.0*inch))
        if chart_sector_path:
             charts_row.append(Image(chart_sector_path, width=2.4*inch, height=1.8*inch))
        if chart_factors_path and not chart_sector_path: # Backup if no sector
             charts_row.append(Image(chart_factors_path, width=2.4*inch, height=1.8*inch))
             
        if charts_row:
             # Just put in table
             cw = [3.5*inch, 3.5*inch] if len(charts_row) >= 2 else [6*inch]
             c_table = Table([charts_row], colWidths=cw)
             c_table.setStyle(TableStyle([('VALIGN', (0,0), (-1,-1), 'CENTER'), ('ALIGN', (0,0), (-1,-1), 'CENTER')]))
             elements.append(c_table)
             elements.append(Spacer(1, 0.2*inch))

        # C. Holdings Table
        elements.append(Paragraph("Selected Holdings (Top 25)", self.styles["SectionHeader"]))
        
        # Prepare DF for table
        # Columns: Ticker, Name, Sector, Weight, Comp, Value, Quality, Mom, Vol
        
        disp_cols = {
            "Ticker": [], "Name": [], "Sector": [], "Weight": [], "Composite": [], 
            "Val": [], "Qly": [], "Mom": [], "Vol": []
        }
        
        # Sort
        df_sorted = df.sort_values("WEIGHT_PCT", ascending=False).head(25)
        
        for _, row in df_sorted.iterrows():
            # Ticker Consistency
            ticker = row.get("ticker", "") or row.name
            
            # Helper
            def g(k): return row.get(k)
            
            disp_cols["Ticker"].append(ticker)
            disp_cols["Name"].append(str(g("SECURITY_NAME"))[:20]) # Truncate
            disp_cols["Sector"].append(str(g("GICS_SECTOR_NAME"))[:15])
            
            w = g("WEIGHT_PCT")
            disp_cols["Weight"].append(f"{w*100:.2f}%" if pd.notna(w) else "N/A")
            
            disp_cols["Composite"].append(fmt_score(g("COMPOSITE_SCORE")))
            
            # Factor Scores (Raw or Z?)
            # Usually users want to see the score used for ranking
            disp_cols["Val"].append(fmt_score(g("VALUE_SCORE") or g("value_score")))
            disp_cols["Qly"].append(fmt_score(g("QUALITY_SCORE") or g("quality_score")))
            disp_cols["Mom"].append(fmt_score(g("MOMENTUM_SCORE") or g("momentum_score")))
            disp_cols["Vol"].append(fmt_score(g("LOWVOL_SCORE") or g("lowvol_score")))
            
        df_disp = pd.DataFrame(disp_cols)
        
        # Widths
        t_widths = [0.8*inch, 1.4*inch, 1.2*inch, 0.7*inch, 0.7*inch, 0.5*inch, 0.5*inch, 0.5*inch, 0.5*inch]
        # Aligns: Center first 3, Right rest
        t_aligns = ['LEFT', 'LEFT', 'LEFT'] + ['RIGHT']*6
        
        t_holdings = styled_table(df_disp, t_widths, t_aligns)
        elements.append(t_holdings)
        
        # --- PAGE 2: EXPLANATION ---
        if explanation_md:
            elements.append(PageBreak())
            
            # Title only if not in MD (Assumed prompt puts h1)
            # Use parsed markdown
            md_flowables = parse_markdown(explanation_md, self.styles)
            elements.extend(md_flowables)
            
            elements.append(Spacer(1, 0.3*inch))
            
            # Data Coverage Box
            cov = expl_res.get("data_coverage", {}) or pack.get("data_coverage", {})
            if cov and cov.get("missing_fields"):
                elements.append(Paragraph("Data Limitations & Coverage", self.styles["SubHeader"]))
                missing_txt = ", ".join(cov['missing_fields'])
                elements.append(Paragraph(f"Missing attributes impacted analysis: <font color='red'>{missing_txt}</font>", self.styles["Normal"]))
                elements.append(Spacer(1, 0.2*inch))
                
            # Full Evidence Table (if strict consistency required)
            # We already showed holdings table. evidence pack has 'raw' metrics.
            # Let's show a "Fundamentals" table for the top 10 to prove numbers.
            elements.append(Paragraph("Fundamental Evidence (Top 10)", self.styles["SectionHeader"]))
            
            ev_cols = {"Ticker": [], "PE": [], "PB": [], "ROE": [], "OpMargin": [], "Vol60D": []}
            
            # Join from evidence pack
            ev_list = pack.get("holdings_evidence", [])
            # Filter top 10 from pack (it usually has top k)
            for item in ev_list[:10]:
                ev_cols["Ticker"].append(item.get("ticker"))
                raw = item.get("raw", {})
                ev_cols["PE"].append(fmt_num(raw.get("pe")))
                ev_cols["PB"].append(fmt_num(raw.get("pb")))
                ev_cols["ROE"].append(fmt_pct(raw.get("roe")/100.0) if raw.get("roe") else "N/A") 
                ev_cols["OpMargin"].append(fmt_pct(raw.get("margin")/100.0) if raw.get("margin") else "N/A")
                ev_cols["Vol60D"].append(fmt_pct(raw.get("vol_60d")/100.0) if raw.get("vol_60d") else "N/A")
                
            df_ev = pd.DataFrame(ev_cols)
            t_ev = styled_table(df_ev, [0.8*inch] + [1.2*inch]*5, ['LEFT'] + ['RIGHT']*5)
            elements.append(t_ev)

        # --- Build ---
        doc.build(elements, onFirstPage=draw_header_footer, onLaterPages=draw_header_footer)
        buffer.seek(0)
        return buffer.read()

