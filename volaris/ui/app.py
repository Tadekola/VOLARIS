"""
VOLARIS Professional Desk UI

Streamlit-based dashboard for visualizing VOLARIS outputs.
This is a READ-ONLY interface - it does not execute trades.

Usage:
    streamlit run volaris/ui/app.py
"""

import sys
import os
from pathlib import Path

# Add project root to path for imports
_project_root = Path(__file__).parent.parent.parent
if str(_project_root) not in sys.path:
    sys.path.insert(0, str(_project_root))

import streamlit as st
from datetime import date

from volaris.ui.models import UIConfig
from volaris.ui.loader import OutputLoader
from volaris.ui.render import (
    render_header,
    render_no_data_banner,
    render_no_trade_banner,
    render_regime_card,
    render_confidence_card,
    render_recommendations_table,
    render_ticket_preview,
    render_ticket_full,
    render_management_section,
    render_portfolio_summary,
    render_export_links,
)
from volaris.ui.charts import (
    create_candidates_chart,
    create_confidence_chart,
    create_approval_rate_chart,
    create_summary_stats,
)
from volaris.ui.runner import run_volaris_cli, check_cli_available


# =============================================================================
# Page Configuration
# =============================================================================

st.set_page_config(
    page_title="VOLARIS",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded",
)

# =============================================================================
# Professional Dark Theme CSS
# =============================================================================
# Institutional, restrained design - no neon, no retail green/red dominance

st.markdown("""
<style>
    /* Color variables */
    :root {
        --bg-primary: #0E1117;
        --bg-card: #1E2530;
        --bg-muted: #161B22;
        --text-primary: #FAFAFA;
        --text-secondary: #8B949E;
        --accent: #58A6FF;
        --warning: #D29922;
        --critical: #DA3633;
        --border: #30363D;
    }
    
    /* Metric cards - muted, professional */
    .stMetric {
        background-color: var(--bg-card);
        padding: 12px;
        border-radius: 6px;
        border: 1px solid var(--border);
    }
    
    .stMetric label {
        color: var(--text-secondary) !important;
        font-size: 0.85rem;
    }
    
    .stMetric [data-testid="stMetricValue"] {
        color: var(--text-primary) !important;
        font-weight: 500;
    }
    
    /* Alerts - professional styling */
    .stAlert {
        border-radius: 6px;
        border-width: 1px;
    }
    
    /* Warning alerts - amber, not yellow */
    div[data-baseweb="notification"][kind="warning"] {
        background-color: rgba(210, 153, 34, 0.1);
        border-color: var(--warning);
    }
    
    /* Error alerts - only for critical */
    div[data-baseweb="notification"][kind="negative"] {
        background-color: rgba(218, 54, 51, 0.1);
        border-color: var(--critical);
    }
    
    /* Tables - right-align numerics */
    .stDataFrame [data-testid="StyledDataFrameDataCell"] {
        text-align: right;
    }
    
    /* Code blocks - muted */
    code {
        background-color: var(--bg-muted);
        color: var(--text-primary);
        padding: 2px 6px;
        border-radius: 4px;
    }
    
    /* Sidebar */
    [data-testid="stSidebar"] {
        background-color: var(--bg-card);
    }
    
    [data-testid="stSidebar"] .stRadio label {
        color: var(--text-secondary);
    }
    
    /* Dividers */
    hr {
        border-color: var(--border);
        opacity: 0.5;
    }
    
    /* Headers */
    h1, h2, h3 {
        color: var(--text-primary) !important;
    }
    
    /* Captions - readable but subdued */
    .stCaption, small {
        color: var(--text-secondary) !important;
    }
    
    /* Links - accent color */
    a {
        color: var(--accent) !important;
    }
    
    /* Remove bright success green - use muted */
    div[data-baseweb="notification"][kind="positive"] {
        background-color: rgba(88, 166, 255, 0.1);
        border-color: var(--accent);
    }
</style>
""", unsafe_allow_html=True)


# =============================================================================
# Initialize State
# =============================================================================

def init_state():
    """Initialize session state."""
    if "config" not in st.session_state:
        st.session_state.config = UIConfig()
    
    if "loader" not in st.session_state:
        st.session_state.loader = OutputLoader(st.session_state.config)
    
    if "selected_date" not in st.session_state:
        st.session_state.selected_date = None
    
    if "run_confirmed" not in st.session_state:
        st.session_state.run_confirmed = False


init_state()


# =============================================================================
# Sidebar Navigation
# =============================================================================

def render_sidebar():
    """Render sidebar with navigation and controls."""
    with st.sidebar:
        st.title("📊 VOLARIS")
        st.caption("Professional Desk UI")
        
        st.divider()
        
        # Page selection
        page = st.radio(
            "Navigation",
            ["Today", "Trade Tickets", "Portfolio & Risk", "Management", "History"],
            key="nav_page",
        )
        
        st.divider()
        
        # Date selector
        loader = st.session_state.loader
        available_dates = loader.get_available_dates()
        
        if available_dates:
            st.subheader("📅 Run Date")
            selected_date = st.selectbox(
                "Select run date:",
                options=available_dates,
                format_func=lambda d: d.isoformat(),
                key="date_select",
            )
            st.session_state.selected_date = selected_date
        else:
            st.session_state.selected_date = None
            st.caption("No runs available")
        
        st.divider()
        
        # Refresh button
        if st.button("🔄 Refresh Data", use_container_width=True):
            st.session_state.loader = OutputLoader(st.session_state.config)
            st.rerun()
        
        st.divider()
        
        # Footer
        st.caption("Read-Only Dashboard")
        st.caption("No trade execution")
        
        return page


# =============================================================================
# Page 1: Today (Dashboard)
# =============================================================================

def page_today():
    """Render the Today dashboard page."""
    loader = st.session_state.loader
    selected_date = st.session_state.selected_date
    
    # Check for data
    if selected_date is None:
        render_header("Today")
        render_no_data_banner()
        render_run_section()
        return
    
    # Load summary
    summary = loader.load_run_summary(selected_date)
    
    # Header
    render_header(
        "Today",
        run_date=selected_date.isoformat(),
        providers=summary.providers if summary.providers else "—",
    )
    
    # Symbols
    if summary.symbols:
        st.caption(f"Symbols: {', '.join(summary.symbols)}")
    
    st.divider()
    
    # NO-TRADE banner if applicable
    if summary.has_recommendations and summary.approved_count == 0:
        render_no_trade_banner(summary.rejected_summary)
        st.divider()
    
    # Regime and Confidence cards
    col1, col2 = st.columns(2)
    
    with col1:
        render_regime_card(summary.regime)
    
    with col2:
        render_confidence_card(summary.confidence)
    
    st.divider()
    
    # Recommendations table
    selected_idx = render_recommendations_table(summary.recommendations)
    
    st.divider()
    
    # Ticket preview
    if selected_idx is not None and summary.tickets:
        if selected_idx < len(summary.tickets):
            render_ticket_preview(summary.tickets[selected_idx])
        elif summary.recommendations:
            # Try to find matching ticket by ID
            rec = summary.recommendations[selected_idx]
            matching = [t for t in summary.tickets if rec.underlying in t.underlying]
            if matching:
                render_ticket_preview(matching[0])
    
    st.divider()
    
    # Export links
    render_export_links(
        selected_date.isoformat(),
        loader.get_tickets_csv_path(selected_date),
        loader.get_tickets_txt_path(selected_date),
        loader.get_recommendations_json_path(selected_date),
    )
    
    st.divider()
    
    # Run section
    render_run_section()


def render_run_section():
    """Render the Run VOLARIS section."""
    st.subheader("▶️ Run VOLARIS")
    
    # Check CLI availability
    cli_available, cli_message = check_cli_available()
    
    if not cli_available:
        st.error(f"CLI not available: {cli_message}")
        return
    
    # Confirmation checkbox
    confirmed = st.checkbox(
        "I understand this is **recommendation-only** — no trades will be executed",
        key="run_confirm_checkbox",
    )
    
    col1, col2 = st.columns(2)
    
    with col1:
        dry_run = st.checkbox("Dry run (no file exports)", value=False)
    
    with col2:
        symbols = st.text_input(
            "Symbols (optional)",
            placeholder="SPY,QQQ,IWM",
            help="Leave empty to use default universe",
        )
    
    # Run button
    if st.button("▶️ Run VOLARIS Now", disabled=not confirmed, use_container_width=True):
        with st.spinner("Running VOLARIS pipeline..."):
            result = run_volaris_cli(
                dry_run=dry_run,
                symbols=symbols if symbols else None,
            )
        
        # Show results
        if result.success:
            st.success(f"✅ Run completed in {result.duration_seconds:.1f}s")
        else:
            st.error(f"❌ Run failed (exit code {result.exit_code})")
        
        # Show output in expander
        with st.expander("📋 Run Output", expanded=not result.success):
            if result.stdout:
                st.code(result.stdout, language=None)
            if result.stderr:
                st.error("Errors:")
                st.code(result.stderr, language=None)
        
        # Refresh to show new data
        if result.success:
            st.session_state.loader = OutputLoader(st.session_state.config)
            st.rerun()


# =============================================================================
# Page 2: Trade Tickets
# =============================================================================

def page_tickets():
    """Render the Trade Tickets page."""
    loader = st.session_state.loader
    selected_date = st.session_state.selected_date
    
    render_header("Trade Tickets")
    
    if selected_date is None:
        st.info("No runs available. Generate data using the Today page.")
        return
    
    # Load summary for tickets
    summary = loader.load_run_summary(selected_date)
    
    if not summary.tickets:
        st.info(f"No tickets found for {selected_date.isoformat()}")
        return
    
    st.caption(f"Run Date: {selected_date.isoformat()} | {len(summary.tickets)} tickets")
    
    st.divider()
    
    # Ticket selector
    ticket_options = [f"{t.ticket_id} ({t.strategy} {t.underlying})" for t in summary.tickets]
    selected_ticket_idx = st.selectbox(
        "Select Ticket:",
        options=range(len(summary.tickets)),
        format_func=lambda i: ticket_options[i],
        key="ticket_select",
    )
    
    st.divider()
    
    # Render selected ticket
    if selected_ticket_idx is not None:
        render_ticket_full(summary.tickets[selected_ticket_idx])


# =============================================================================
# Page 3: Portfolio & Risk
# =============================================================================

def page_portfolio():
    """Render the Portfolio & Risk page."""
    loader = st.session_state.loader
    
    render_header("Portfolio & Risk")
    
    # Load portfolio
    portfolio = loader.load_portfolio()
    
    render_portfolio_summary(portfolio)
    
    st.divider()
    
    # Positions table
    if portfolio.positions:
        st.subheader("📋 Open Positions")
        
        table_data = []
        for pos in portfolio.positions:
            table_data.append({
                "ID": pos.position_id,
                "Symbol": pos.symbol,
                "Strategy": pos.strategy,
                "Entry": pos.entry_date,
                "P&L": f"${pos.current_pnl:+,.0f}",
                "Max Loss": f"${pos.max_loss:,.0f}",
                "Delta": f"{pos.delta:+.2f}",
                "Theta": f"${pos.theta:+.0f}",
            })
        
        st.dataframe(table_data, use_container_width=True, hide_index=True)


# =============================================================================
# Page 4: Management
# =============================================================================

def page_management():
    """Render the Management page."""
    loader = st.session_state.loader
    selected_date = st.session_state.selected_date
    
    render_header("Management Decisions")
    
    if selected_date is None:
        st.info("No runs available.")
        return
    
    # Load summary for management
    summary = loader.load_run_summary(selected_date)
    
    st.caption(f"Run Date: {selected_date.isoformat()}")
    
    st.divider()
    
    render_management_section(summary.management_decisions)


# =============================================================================
# Page 5: History
# =============================================================================

def page_history():
    """Render the History page."""
    loader = st.session_state.loader
    
    render_header("History")
    
    # Load history
    history = loader.load_history(limit=30)
    
    if not history:
        st.info("No history available. Run VOLARIS multiple times to see trends.")
        return
    
    # Summary stats
    stats = create_summary_stats(history)
    
    col1, col2, col3, col4 = st.columns(4)
    with col1:
        st.metric("Total Runs", stats["total_runs"])
    with col2:
        st.metric("Avg Candidates", f"{stats['avg_candidates']:.1f}")
    with col3:
        st.metric("Avg Approved", f"{stats['avg_approved']:.1f}")
    with col4:
        st.metric("Avg Confidence", f"{stats['avg_confidence']:.0f}%")
    
    st.divider()
    
    # Charts
    col1, col2 = st.columns(2)
    
    with col1:
        st.subheader("📈 Candidates Over Time")
        fig1 = create_candidates_chart(history)
        st.pyplot(fig1)
    
    with col2:
        st.subheader("📊 Confidence Over Time")
        fig2 = create_confidence_chart(history)
        st.pyplot(fig2)
    
    st.divider()
    
    # Approval rate chart
    st.subheader("📉 Approval Rate Over Time")
    fig3 = create_approval_rate_chart(history)
    st.pyplot(fig3)
    
    st.divider()
    
    # History table
    st.subheader("📋 Run History")
    
    table_data = []
    for h in reversed(history):  # Newest first
        table_data.append({
            "Date": h.run_date.isoformat(),
            "Candidates": h.candidates,
            "Approved": h.approved,
            "Confidence": f"{h.confidence * 100 if h.confidence <= 1 else h.confidence:.0f}%",
            "Providers": h.providers or "—",
        })
    
    st.dataframe(table_data, use_container_width=True, hide_index=True)


# =============================================================================
# Main App
# =============================================================================

def main():
    """Main app entry point."""
    # Render sidebar and get selected page
    page = render_sidebar()
    
    # Route to page
    if page == "Today":
        page_today()
    elif page == "Trade Tickets":
        page_tickets()
    elif page == "Portfolio & Risk":
        page_portfolio()
    elif page == "Management":
        page_management()
    elif page == "History":
        page_history()


if __name__ == "__main__":
    main()
