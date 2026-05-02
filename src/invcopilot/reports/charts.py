"""
Charts Generator for PDF Reports.
Uses matplotlib to generate static images.
"""
import io
import os
import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
from typing import Optional, Dict

from invcopilot.logging import get_logger
from invcopilot.reports.theme import COLOR_PRIMARY, COLOR_ACCENT, COLOR_BG_CARD, COLOR_TEXT, COLOR_MUTED

logger = get_logger(__name__)

# Style config
plt.style.use('bmh') # Clean style
# Override colors
plt.rcParams['axes.facecolor'] = 'white'
plt.rcParams['figure.facecolor'] = 'white'
# Matplotlib needs #RRGGBB, ReportLab hexval() returns 0x...
def to_hex(c): return c.hexval().replace("0x", "#")

plt.rcParams['text.color'] = to_hex(COLOR_TEXT)
plt.rcParams['axes.labelcolor'] = to_hex(COLOR_MUTED)
plt.rcParams['xtick.color'] = to_hex(COLOR_MUTED)
plt.rcParams['ytick.color'] = to_hex(COLOR_MUTED)

CACHE_DIR = ".cache/reports"

def _get_cache_path(run_id: str, chart_name: str) -> str:
    """Returns absolute path for cached chart."""
    path = os.path.join(CACHE_DIR, run_id)
    os.makedirs(path, exist_ok=True)
    return os.path.join(path, f"{chart_name}.png")

def _save_chart(fig, path: str) -> bool:
    """Saves figure to path."""
    try:
        fig.savefig(path, format='png', dpi=150, bbox_inches='tight')
        plt.close(fig)
        return True
    except Exception as e:
        logger.error(f"Failed to save chart to {path}", error=str(e))
        plt.close(fig)
        return False

def chart_weights_top10(df: pd.DataFrame, run_id: str) -> Optional[str]:
    """
    Generates top 10 weights bar chart.
    Returns path to PNG.
    """
    path = _get_cache_path(run_id, "weights_top10")
    if os.path.exists(path):
        return path
        
    try:
        if df.empty or "WEIGHT_PCT" not in df.columns:
            return None
            
        plot_df = df.sort_values("WEIGHT_PCT", ascending=True).tail(10)
        
        fig, ax = plt.subplots(figsize=(6, 3))
        
        # Labels
        labels = plot_df["ticker"] if "ticker" in plot_df.columns else plot_df.index
        
        bars = ax.barh(labels, plot_df["WEIGHT_PCT"], color=to_hex(COLOR_PRIMARY), alpha=0.9)
        
        ax.set_title(f"Top {len(plot_df)} Allocation", fontsize=10, loc='left', pad=10)
        ax.tick_params(axis='both', which='major', labelsize=8)
        ax.spines['right'].set_visible(False)
        ax.spines['top'].set_visible(False)
        ax.grid(axis='x', alpha=0.3)
        
        # Add labels
        for rect in bars:
            width = rect.get_width()
            if width > 0:
                ax.text(width + 0.002, rect.get_y() + rect.get_height()/2, 
                        f'{width*100:.1f}%', ha='left', va='center', fontsize=7)
        
        plt.tight_layout()
        if _save_chart(fig, path):
            return path
        return None
        
    except Exception as e:
        logger.error("Failed to generate weights chart", error=str(e))
        return None

def chart_sector_alloc(df: pd.DataFrame, run_id: str) -> Optional[str]:
    """Generates sector donut chart."""
    path = _get_cache_path(run_id, "sector_alloc")
    if os.path.exists(path):
        return path
        
    try:
        if df.empty or "GICS_SECTOR_NAME" not in df.columns or "WEIGHT_PCT" not in df.columns:
            return None
            
        sectors = df.groupby("GICS_SECTOR_NAME")["WEIGHT_PCT"].sum().sort_values(ascending=False)
        if sectors.empty:
            return None
            
        fig, ax = plt.subplots(figsize=(4, 3))
        
        # Colors: use tab20c
        colors = plt.cm.tab20c.colors
        
        wedges, texts, autotexts = ax.pie(
            sectors, 
            autopct='%1.0f%%',
            startangle=90,
            colors=colors,
            pctdistance=0.85,
            wedgeprops=dict(width=0.4, edgecolor='w')
        )
        
        ax.legend(
            wedges, 
            sectors.index[:5], 
            title="Top Sectors",
            loc="center left",
            bbox_to_anchor=(1, 0, 0.5, 1),
            fontsize=7,
            frameon=False
        )
        
        plt.setp(autotexts, size=7, weight="bold", color="white")
        ax.set_title("Sector Allocation", fontsize=10, loc='left')
        
        plt.tight_layout()
        if _save_chart(fig, path):
            return path
        return None
        
    except Exception as e:
        logger.error("Failed to generate sector chart", error=str(e))
        return None

def chart_factor_weights(factor_map: Dict[str, float], run_id: str) -> Optional[str]:
    """
    Generates factor weights bar chart.
    Normalizes weights to sum to 100% for display.
    """
    path = _get_cache_path(run_id, "factor_settings")
    if os.path.exists(path):
        return path
        
    try:
        if not factor_map:
            return None
            
        # Normalize
        total = sum(factor_map.values())
        if total <= 0: return None
        
        norm_map = {k: v/total for k,v in factor_map.items()}
        # Sort
        sorted_factors = sorted(norm_map.items(), key=lambda x: x[1], reverse=False) # Asc for hbar
        keys = [x[0].replace("_", " ").title() for x in sorted_factors]
        vals = [x[1] for x in sorted_factors]
        
        fig, ax = plt.subplots(figsize=(3, 2.5))
        
        bars = ax.barh(keys, vals, color=to_hex(COLOR_ACCENT), alpha=0.9)
        
        ax.set_title(f"Target Factor Exposure", fontsize=9, loc='left')
        ax.spines['right'].set_visible(False)
        ax.spines['top'].set_visible(False)
        ax.spines['bottom'].set_visible(False)
        ax.set_xticks([]) # Hide x axis
        
        # Labels inside
        for rect in bars:
            width = rect.get_width()
            ax.text(width + 0.02, rect.get_y() + rect.get_height()/2, 
                    f'{width*100:.0f}%', ha='left', va='center', fontsize=7)
                    
        plt.tight_layout()
        if _save_chart(fig, path):
            return path
        return None
        
    except Exception as e:
        logger.error("Failed to factor chart", error=str(e))
        return None
