"""
History Charts

Matplotlib-based charts for VOLARIS history visualization.
"""

import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from datetime import date
from typing import List, Tuple
import io

from .models import HistoryEntry


def create_candidates_chart(history: List[HistoryEntry]) -> plt.Figure:
    """
    Create line chart of candidates over time.
    
    Returns matplotlib Figure for Streamlit display.
    """
    fig, ax = plt.subplots(figsize=(8, 4))
    
    if not history:
        ax.text(0.5, 0.5, "No history data", ha="center", va="center", fontsize=12)
        ax.set_xlim(0, 1)
        ax.set_ylim(0, 1)
        return fig
    
    dates = [h.run_date for h in history]
    candidates = [h.candidates for h in history]
    approved = [h.approved for h in history]
    
    # Plot lines
    ax.plot(dates, candidates, "b-o", label="Candidates", markersize=6)
    ax.plot(dates, approved, "g-s", label="Approved", markersize=6)
    
    # Styling
    ax.set_xlabel("Date")
    ax.set_ylabel("Count")
    ax.set_title("Candidates & Approved Over Time")
    ax.legend(loc="upper left")
    ax.grid(True, alpha=0.3)
    
    # Format x-axis dates
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%m/%d"))
    ax.xaxis.set_major_locator(mdates.DayLocator(interval=max(1, len(dates) // 7)))
    plt.xticks(rotation=45)
    
    fig.tight_layout()
    return fig


def create_confidence_chart(history: List[HistoryEntry]) -> plt.Figure:
    """
    Create line chart of confidence over time.
    
    Returns matplotlib Figure for Streamlit display.
    """
    fig, ax = plt.subplots(figsize=(8, 4))
    
    if not history:
        ax.text(0.5, 0.5, "No history data", ha="center", va="center", fontsize=12)
        ax.set_xlim(0, 1)
        ax.set_ylim(0, 1)
        return fig
    
    dates = [h.run_date for h in history]
    confidence = [h.confidence * 100 if h.confidence <= 1 else h.confidence for h in history]
    
    # Plot line
    ax.plot(dates, confidence, "purple", marker="o", markersize=6, linewidth=2)
    
    # Add threshold lines
    ax.axhline(y=80, color="green", linestyle="--", alpha=0.5, label="HIGH threshold")
    ax.axhline(y=60, color="orange", linestyle="--", alpha=0.5, label="MEDIUM threshold")
    
    # Fill areas
    ax.fill_between(dates, confidence, 80, where=[c >= 80 for c in confidence], 
                    color="green", alpha=0.1)
    ax.fill_between(dates, confidence, 60, where=[(60 <= c < 80) for c in confidence],
                    color="orange", alpha=0.1)
    ax.fill_between(dates, confidence, 0, where=[c < 60 for c in confidence],
                    color="red", alpha=0.1)
    
    # Styling
    ax.set_xlabel("Date")
    ax.set_ylabel("Confidence %")
    ax.set_title("Data Confidence Over Time")
    ax.set_ylim(0, 100)
    ax.legend(loc="lower left")
    ax.grid(True, alpha=0.3)
    
    # Format x-axis dates
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%m/%d"))
    ax.xaxis.set_major_locator(mdates.DayLocator(interval=max(1, len(dates) // 7)))
    plt.xticks(rotation=45)
    
    fig.tight_layout()
    return fig


def create_approval_rate_chart(history: List[HistoryEntry]) -> plt.Figure:
    """
    Create bar chart of approval rate over time.
    
    Returns matplotlib Figure for Streamlit display.
    """
    fig, ax = plt.subplots(figsize=(8, 4))
    
    if not history:
        ax.text(0.5, 0.5, "No history data", ha="center", va="center", fontsize=12)
        ax.set_xlim(0, 1)
        ax.set_ylim(0, 1)
        return fig
    
    dates = [h.run_date for h in history]
    rates = [
        (h.approved / h.candidates * 100) if h.candidates > 0 else 0
        for h in history
    ]
    
    # Create bars with color based on rate
    colors = ["green" if r >= 50 else "orange" if r >= 25 else "red" for r in rates]
    bars = ax.bar(dates, rates, color=colors, alpha=0.7, width=0.8)
    
    # Add value labels on bars
    for bar, rate in zip(bars, rates):
        if rate > 0:
            ax.text(
                bar.get_x() + bar.get_width() / 2,
                bar.get_height() + 1,
                f"{rate:.0f}%",
                ha="center",
                va="bottom",
                fontsize=8,
            )
    
    # Styling
    ax.set_xlabel("Date")
    ax.set_ylabel("Approval Rate %")
    ax.set_title("Trade Approval Rate Over Time")
    ax.set_ylim(0, 100)
    ax.grid(True, alpha=0.3, axis="y")
    
    # Format x-axis dates
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%m/%d"))
    plt.xticks(rotation=45)
    
    fig.tight_layout()
    return fig


def create_summary_stats(history: List[HistoryEntry]) -> dict:
    """
    Calculate summary statistics from history.
    
    Returns dict with key metrics.
    """
    if not history:
        return {
            "total_runs": 0,
            "avg_candidates": 0,
            "avg_approved": 0,
            "avg_confidence": 0,
            "best_day": None,
            "worst_day": None,
        }
    
    total_runs = len(history)
    avg_candidates = sum(h.candidates for h in history) / total_runs
    avg_approved = sum(h.approved for h in history) / total_runs
    avg_confidence = sum(h.confidence for h in history) / total_runs
    
    # Find best/worst days by approved count
    best = max(history, key=lambda h: h.approved)
    worst = min(history, key=lambda h: h.approved)
    
    return {
        "total_runs": total_runs,
        "avg_candidates": avg_candidates,
        "avg_approved": avg_approved,
        "avg_confidence": avg_confidence * 100 if avg_confidence <= 1 else avg_confidence,
        "best_day": best.run_date,
        "best_approved": best.approved,
        "worst_day": worst.run_date,
        "worst_approved": worst.approved,
    }
