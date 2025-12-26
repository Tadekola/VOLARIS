"""
UI Render Components

Reusable Streamlit components for the VOLARIS dashboard.
Professional, institutional visual design.
"""

import streamlit as st
from typing import List, Optional

from .models import (
    RunSummary,
    RegimeDisplay,
    ConfidenceDisplay,
    RecommendationDisplay,
    TicketDisplay,
    ManagementDisplay,
    PortfolioDisplay,
)

# =============================================================================
# Professional Color Palette
# =============================================================================
# Institutional, restrained, low-arousal design
# No neon colors, no retail-style green/red dominance

COLORS = {
    "background": "#0E1117",      # Page background
    "card": "#1E2530",            # Cards, panels
    "card_muted": "#161B22",      # Muted/secondary rows
    "text_primary": "#FAFAFA",    # Headings, key data
    "text_secondary": "#8B949E",  # Labels, captions
    "accent": "#58A6FF",          # Links, highlights (muted blue)
    "warning": "#D29922",         # LOW confidence, caution (amber)
    "critical": "#DA3633",        # FORCE_EXIT, blocking issues only
    "border": "#30363D",          # Subtle borders
}


def render_header(title: str, run_date: Optional[str] = None, providers: str = "") -> None:
    """Render page header with run info."""
    col1, col2 = st.columns([3, 1])
    
    with col1:
        st.title(f"📊 {title}")
    
    with col2:
        if run_date:
            st.caption(f"Run Date: **{run_date}**")
        if providers:
            st.caption(f"Providers: `{providers}`")


def render_no_data_banner() -> None:
    """Render banner when no data is available."""
    st.warning(
        """
        ### No VOLARIS Runs Found
        
        No output files found in the `outputs/` directory.
        
        **To generate data:**
        ```bash
        python -m volaris.run.cli
        ```
        
        Or use the **Run VOLARIS Now** button on this page.
        """
    )


def render_no_trade_banner(rejected_summary: str = "") -> None:
    """Render prominent NO-TRADE banner."""
    st.error(
        """
        ## ⛔ NO TRADES RECOMMENDED TODAY
        
        The analysis completed but no trades met approval criteria.
        """
    )
    if rejected_summary:
        st.caption(f"Rejection reasons: {rejected_summary}")


def render_regime_card(regime: RegimeDisplay) -> None:
    """Render regime summary card with full enum names."""
    st.subheader("📈 Market Regime")
    
    col1, col2 = st.columns(2)
    
    with col1:
        # Vol regime - full name, subtle indicator
        vol_indicator = {
            "LOW_IV": "◇",
            "NORMAL_IV": "◆",
            "HIGH_IV": "◈",
            "STRESSED_IV": "◉",
        }.get(regime.vol_regime.upper(), "○")
        st.markdown(f"**Volatility**")
        st.markdown(f"{vol_indicator} `{regime.vol_regime}`")
        
        # Event risk - full name
        event_indicator = {
            "NORMAL": "○",
            "ELEVATED": "◈",
            "AVOID_SHORT_PREMIUM": "●",
        }.get(regime.event_risk.upper(), "○")
        st.markdown(f"**Event Risk**")
        st.markdown(f"{event_indicator} `{regime.event_risk}`")
    
    with col2:
        # Trend regime - full name
        trend_indicator = {
            "RANGE_BOUND": "↔",
            "TRENDING_UP": "↗",
            "TRENDING_DOWN": "↘",
            "TRANSITION": "⟳",
        }.get(regime.trend_regime.upper(), "○")
        st.markdown(f"**Trend**")
        st.markdown(f"{trend_indicator} `{regime.trend_regime}`")
        
        # Regime confidence
        conf_pct = regime.confidence * 100 if regime.confidence <= 1 else regime.confidence
        st.markdown(f"**Regime Confidence**")
        st.markdown(f"**{conf_pct:.0f}%**")


def render_confidence_card(confidence: ConfidenceDisplay) -> None:
    """Render data confidence card with proper missing data handling."""
    st.subheader("🎯 Data Confidence")
    
    # Check if confidence data is missing (pre-validation runs)
    if confidence.is_missing:
        st.warning(
            """
            ⚠️ **Confidence data missing**
            
            This run predates the validation layer (Phase 8.6).
            Data confidence metrics are not available.
            """
        )
        return
    
    col1, col2 = st.columns(2)
    
    with col1:
        # Level display with appropriate styling
        level_upper = confidence.level.upper()
        if level_upper == "HIGH":
            st.markdown(f"**Level:** `{confidence.level}`")
            st.caption("Data sources aligned")
        elif level_upper == "MEDIUM":
            st.markdown(f"**Level:** ⚠️ `{confidence.level}`")
            st.caption("Minor discrepancies detected")
        elif level_upper == "LOW":
            # Amber warning for LOW - not red
            st.markdown(
                f"""<div style="background-color: {COLORS['warning']}22; 
                padding: 10px; border-radius: 5px; border-left: 3px solid {COLORS['warning']};">
                <strong>Level:</strong> ⚠️ <code>{confidence.level}</code><br>
                <small>Exercise caution with recommendations</small>
                </div>""",
                unsafe_allow_html=True
            )
        else:
            st.markdown(f"**Level:** `{confidence.level}`")
        
        st.markdown(f"**Score:** `{confidence.score:.2f}`")
    
    with col2:
        # Provider info
        if confidence.providers_total > 0:
            st.markdown(f"**Providers:** {confidence.providers_active}/{confidence.providers_total} active")
        else:
            st.markdown("**Providers:** —")
        
        if confidence.providers_list:
            st.caption(f"Sources: {', '.join(confidence.providers_list)}")
        
        # Warnings (amber)
        if confidence.warnings:
            st.markdown(f"⚠️ {len(confidence.warnings)} warning(s)")
            for w in confidence.warnings[:3]:  # Show max 3
                st.caption(f"• {w}")
        
        # Blocking issues (red - critical only)
        if confidence.blocking_issues:
            st.markdown(
                f"""<div style="color: {COLORS['critical']};">
                🚫 {len(confidence.blocking_issues)} blocking issue(s)
                </div>""",
                unsafe_allow_html=True
            )
            for issue in confidence.blocking_issues[:3]:
                st.caption(f"• {issue}")


def render_recommendations_table(recommendations: List[RecommendationDisplay]) -> Optional[int]:
    """
    Render recommendations table with selection.
    Includes Risk % column, right-aligned numerics, muted non-primary rows.
    
    Returns index of selected row, or None.
    """
    if not recommendations:
        st.info("No recommendations for this run.")
        return None
    
    st.subheader(f"🎯 Top Trades ({len(recommendations)} recommendations)")
    
    # Build table with improved columns
    table_data = []
    for rec in recommendations:
        table_data.append({
            "#": rec.rank,
            "Strategy": rec.strategy_type.replace("_", " ").title(),
            "Symbol": rec.underlying,
            "Score": rec.score,
            "Contracts": rec.contracts,
            "Max Loss": rec.max_loss,
            "Max Profit": rec.max_profit,
            "Risk %": rec.risk_pct,
            "DTE": rec.dte if rec.dte else "—",
        })
    
    # Display as dataframe with column config for formatting
    st.dataframe(
        table_data,
        use_container_width=True,
        hide_index=True,
        column_config={
            "#": st.column_config.NumberColumn("Rank", width="small"),
            "Strategy": st.column_config.TextColumn("Strategy", width="medium"),
            "Symbol": st.column_config.TextColumn("Symbol", width="small"),
            "Score": st.column_config.NumberColumn("Score", format="%.1f", width="small"),
            "Contracts": st.column_config.NumberColumn("Qty", width="small"),
            "Max Loss": st.column_config.NumberColumn("Max Loss", format="$%.0f", width="small"),
            "Max Profit": st.column_config.NumberColumn("Max Profit", format="$%.0f", width="small"),
            "Risk %": st.column_config.NumberColumn("Risk %", format="%.2f%%", width="small"),
            "DTE": st.column_config.TextColumn("DTE", width="small"),
        },
    )
    
    # Selection for ticket preview
    if len(recommendations) > 0:
        selected = st.selectbox(
            "Select ticket to preview:",
            options=range(len(recommendations)),
            format_func=lambda i: f"#{recommendations[i].rank} — {recommendations[i].strategy_type.replace('_', ' ').title()} on {recommendations[i].underlying}",
            key="rec_select",
        )
        return selected
    
    return None


def render_ticket_preview(ticket: TicketDisplay) -> None:
    """Render ticket preview panel with management plan."""
    st.subheader("📋 Ticket Preview")
    
    if not ticket or not ticket.ticket_id:
        st.info("Select a recommendation above to preview the ticket.")
        return
    
    # Header
    st.markdown(f"**{ticket.ticket_id}**")
    st.caption(f"{ticket.strategy} | {ticket.underlying} | {ticket.expiration} ({ticket.dte} DTE)")
    
    # Key metrics
    col1, col2, col3 = st.columns(3)
    with col1:
        price_str = f"${ticket.target_price:.2f}" if ticket.target_price else "—"
        st.markdown(f"**Target Price**")
        st.markdown(f"`{price_str} {ticket.price_type}`")
    with col2:
        st.markdown(f"**Max Profit**")
        st.markdown(f"`${ticket.max_profit:,.0f}`" if ticket.max_profit else "—")
    with col3:
        st.markdown(f"**Max Loss**")
        st.markdown(f"`${ticket.max_loss:,.0f}`" if ticket.max_loss else "—")
    
    # Management Plan block (read-only, derived from engine)
    st.markdown("---")
    st.markdown("**📋 Management Plan**")
    col1, col2, col3 = st.columns(3)
    with col1:
        st.caption("Take Profit")
        st.markdown("`50% of max profit`")
    with col2:
        st.caption("Stop Loss")
        st.markdown("`75% of max loss`")
    with col3:
        st.caption("Time Exit")
        st.markdown("`7 DTE`")
    
    # Raw text in expander
    with st.expander("Full Ticket Text"):
        st.code(ticket.raw_text, language=None)


def render_ticket_full(ticket: TicketDisplay) -> None:
    """Render full ticket details."""
    if not ticket or not ticket.ticket_id:
        st.info("No ticket selected.")
        return
    
    st.markdown(f"## 📋 {ticket.ticket_id}")
    st.markdown(f"**{ticket.strategy}** on **{ticket.underlying}**")
    st.markdown(f"Expiration: {ticket.expiration} ({ticket.dte} DTE)")
    
    st.divider()
    
    # Metrics row
    col1, col2, col3, col4 = st.columns(4)
    with col1:
        st.metric("Target Price", f"${ticket.target_price:.2f}")
    with col2:
        st.metric("Price Type", ticket.price_type.upper())
    with col3:
        st.metric("Max Profit", f"${ticket.max_profit:,.0f}")
    with col4:
        st.metric("Max Loss", f"${ticket.max_loss:,.0f}")
    
    st.divider()
    
    # Full ticket text
    st.subheader("Full Ticket")
    st.code(ticket.raw_text, language=None)
    
    # Copy button (displays text for manual copy)
    with st.expander("📋 Copy Ticket Text"):
        st.text_area(
            "Select all and copy:",
            value=ticket.raw_text,
            height=300,
            key=f"copy_{ticket.ticket_id}",
        )


def render_management_section(decisions: List[ManagementDisplay]) -> None:
    """Render management decisions grouped by urgency."""
    if not decisions:
        st.info("No management decisions for this run.")
        return
    
    # Group by urgency
    by_urgency = {
        "FORCE_EXIT": [],
        "CUT_LOSS": [],
        "TAKE_PROFIT": [],
        "ROLL": [],
        "HOLD": [],
    }
    
    for dec in decisions:
        urgency = dec.urgency.upper()
        if urgency in by_urgency:
            by_urgency[urgency].append(dec)
        else:
            by_urgency["HOLD"].append(dec)
    
    # FORCE_EXIT - most prominent
    if by_urgency["FORCE_EXIT"]:
        st.error(f"### 🔴 FORCE EXIT ({len(by_urgency['FORCE_EXIT'])})")
        for dec in by_urgency["FORCE_EXIT"]:
            with st.container():
                st.markdown(f"**{dec.position_id}** — IMMEDIATE ACTION REQUIRED")
                if dec.notes:
                    st.caption(dec.notes[0])
                st.markdown(f"P&L: {dec.pnl_pct:+.1%} | Days Held: {dec.days_held}")
            st.divider()
    
    # CUT_LOSS
    if by_urgency["CUT_LOSS"]:
        st.warning(f"### 🟠 CUT LOSS ({len(by_urgency['CUT_LOSS'])})")
        for dec in by_urgency["CUT_LOSS"]:
            st.markdown(f"**{dec.position_id}** — {dec.notes[0] if dec.notes else 'Exit position'}")
    
    # TAKE_PROFIT
    if by_urgency["TAKE_PROFIT"]:
        st.success(f"### 🟢 TAKE PROFIT ({len(by_urgency['TAKE_PROFIT'])})")
        for dec in by_urgency["TAKE_PROFIT"]:
            st.markdown(f"**{dec.position_id}** — {dec.notes[0] if dec.notes else 'Close at profit'}")
    
    # ROLL
    if by_urgency["ROLL"]:
        st.info(f"### 🔵 ROLL ({len(by_urgency['ROLL'])})")
        for dec in by_urgency["ROLL"]:
            st.markdown(f"**{dec.position_id}** — {dec.notes[0] if dec.notes else 'Roll position'}")
    
    # HOLD
    if by_urgency["HOLD"]:
        with st.expander(f"⚪ HOLD ({len(by_urgency['HOLD'])})"):
            for dec in by_urgency["HOLD"]:
                st.markdown(f"**{dec.position_id}** — Continue monitoring")


def render_portfolio_summary(portfolio: PortfolioDisplay) -> None:
    """Render portfolio summary."""
    st.subheader("📊 Portfolio Summary")
    
    if portfolio.total_positions == 0:
        st.info("No open positions found. Load positions from `data/open_positions.json`.")
        return
    
    # Key metrics
    col1, col2, col3 = st.columns(3)
    with col1:
        st.metric("Open Positions", portfolio.total_positions)
    with col2:
        st.metric("Total Risk", f"${portfolio.total_risk:,.0f}")
    with col3:
        risk_pct = (portfolio.total_risk / portfolio.equity * 100) if portfolio.equity else 0
        st.metric("Risk %", f"{risk_pct:.1f}%")
    
    # By strategy / underlying
    col1, col2 = st.columns(2)
    
    with col1:
        st.markdown("**By Strategy**")
        for strategy, count in portfolio.by_strategy.items():
            st.caption(f"• {strategy}: {count} positions")
    
    with col2:
        st.markdown("**By Underlying**")
        for symbol, risk in portfolio.by_underlying.items():
            pct = (risk / portfolio.total_risk * 100) if portfolio.total_risk else 0
            st.caption(f"• {symbol}: ${risk:,.0f} ({pct:.0f}%)")
    
    # Greeks
    st.divider()
    st.markdown("**Greeks Summary**")
    col1, col2, col3 = st.columns(3)
    with col1:
        st.metric("Delta", f"{portfolio.total_delta:+.1f}")
    with col2:
        st.metric("Theta", f"${portfolio.total_theta:+.0f}/day")
    with col3:
        st.metric("Vega", f"${portfolio.total_vega:+.0f}")
    
    # Concentration warnings
    if portfolio.concentration_warnings:
        st.divider()
        st.warning("**⚠️ Concentration Warnings**")
        for warn in portfolio.concentration_warnings:
            st.caption(f"• {warn}")


def render_export_links(run_date: str, csv_path, txt_path, json_path) -> None:
    """Render export file links."""
    st.subheader("📁 Export Files")
    
    col1, col2, col3 = st.columns(3)
    
    with col1:
        if csv_path:
            st.markdown(f"📄 [tickets.csv]({csv_path})")
        else:
            st.caption("📄 tickets.csv (not found)")
    
    with col2:
        if txt_path:
            st.markdown(f"📝 [tickets.txt]({txt_path})")
        else:
            st.caption("📝 tickets.txt (not found)")
    
    with col3:
        if json_path:
            st.markdown(f"📊 [recommendations.json]({json_path})")
        else:
            st.caption("📊 recommendations.json (not found)")
