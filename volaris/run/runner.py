"""
VOLARIS Daily Runner

Main orchestration logic for running the complete VOLARIS pipeline.
"""

import sys
import os
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Dict, List, Optional, Any

_project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)

from regime.models import RegimeState, VolatilityRegime, TrendRegime, EventRisk
from regime import detect_regime

from volaris.permissions import permission_from_regime, PermissionState
from volaris.market_data import get_provider, MarketDataConfig
from volaris.market_data.router import ProviderType, get_providers
from volaris.market_data.models import PriceSnapshot, VolatilitySnapshot, OptionChainSnapshot

from volaris.strategies.iron_condor import generate_iron_condor_candidates
from volaris.strategies.broken_wing_butterfly import generate_bwb_candidates
from volaris.strategies.calendar_diagonal import generate_calendar_diagonal_candidates
from volaris.strategies.directional_debit import generate_directional_debit_candidates
from volaris.strategies.iron_condor.models import StrategyCandidate, OptionChainSnapshot as StrategyChainSnapshot

from volaris.portfolio import aggregate_portfolio
from volaris.portfolio.models import OpenPosition
from volaris.sizing.models import PortfolioSnapshot

from volaris.selection import select_top_trades, SelectionConfig
from volaris.selection.models import TopNRecommendations

from volaris.tickets import build_tickets, render_ticket_text, export_tickets_csv
from volaris.tickets.models import TradeTicket
from volaris.tickets.exporters import render_tickets_summary

from volaris.management import evaluate_positions
from volaris.management.models import TradeManagementDecision, PositionMetrics

from .config import RunnerConfig
from .io import (
    load_open_positions,
    positions_to_metrics,
    save_json,
    save_csv,
    save_text,
)


@dataclass
class SymbolData:
    """Market data for a single symbol."""
    symbol: str
    price: Optional[PriceSnapshot] = None
    volatility: Optional[VolatilitySnapshot] = None
    chains: Dict[date, OptionChainSnapshot] = field(default_factory=dict)
    regime: Optional[RegimeState] = None
    permission: Optional[PermissionState] = None


@dataclass
class RunResult:
    """Result of a VOLARIS daily run."""
    
    run_date: date
    config: RunnerConfig
    
    # Data collected
    symbols_processed: List[str] = field(default_factory=list)
    regimes: Dict[str, RegimeState] = field(default_factory=dict)
    
    # Candidates generated
    candidates_by_strategy: Dict[str, List[StrategyCandidate]] = field(default_factory=dict)
    total_candidates: int = 0
    
    # Selection results
    recommendations: Optional[TopNRecommendations] = None
    tickets: List[TradeTicket] = field(default_factory=list)
    
    # Management results
    management_decisions: List[TradeManagementDecision] = field(default_factory=list)
    
    # Files exported
    files_exported: List[str] = field(default_factory=list)
    
    # Errors
    errors: List[str] = field(default_factory=list)


def _get_provider_type(provider_str: str) -> ProviderType:
    """Convert provider string to enum."""
    mapping = {
        "mock": ProviderType.MOCK,
        "csv": ProviderType.CSV,
        "tradier": ProviderType.TRADIER,
        "yahoo": ProviderType.YAHOO,
        "public": ProviderType.PUBLIC,
    }
    return mapping.get(provider_str, ProviderType.MOCK)


def _build_market_data_config(config: "RunnerConfig") -> MarketDataConfig:
    """Build MarketDataConfig from RunnerConfig."""
    primary_type = _get_provider_type(config.provider)
    additional_types = [_get_provider_type(p) for p in config.additional_providers]
    
    return MarketDataConfig(
        provider=primary_type,
        additional_providers=additional_types,
        tradier_sandbox=config.tradier_sandbox,
    )


def _convert_chain_for_strategy(
    chain: OptionChainSnapshot,
    symbol: str,
) -> StrategyChainSnapshot:
    """Convert market data chain to strategy chain format."""
    from volaris.strategies.iron_condor.models import (
        OptionQuote, OptionType as StratOptionType, GreeksSnapshot, UnderlyingSnapshot
    )
    
    # Build underlying snapshot
    underlying = UnderlyingSnapshot(
        symbol=symbol,
        price=chain.spot_price,
        timestamp=chain.timestamp,
    )
    
    # Convert all options to quotes
    quotes = []
    
    for c in chain.calls:
        quote = OptionQuote(
            symbol=c.symbol,
            underlying=c.underlying,
            expiration=c.expiration,
            strike=c.strike,
            option_type=StratOptionType.CALL,
            bid=c.bid,
            ask=c.ask,
            last=c.last,
            volume=c.volume,
            open_interest=c.open_interest,
            implied_volatility=c.implied_volatility,
            greeks=GreeksSnapshot(
                delta=c.delta or 0,
                gamma=c.gamma or 0,
                theta=c.theta or 0,
                vega=c.vega or 0,
            ) if c.delta else None,
        )
        quotes.append(quote)
    
    for p in chain.puts:
        quote = OptionQuote(
            symbol=p.symbol,
            underlying=p.underlying,
            expiration=p.expiration,
            strike=p.strike,
            option_type=StratOptionType.PUT,
            bid=p.bid,
            ask=p.ask,
            last=p.last,
            volume=p.volume,
            open_interest=p.open_interest,
            implied_volatility=p.implied_volatility,
            greeks=GreeksSnapshot(
                delta=p.delta or 0,
                gamma=p.gamma or 0,
                theta=p.theta or 0,
                vega=p.vega or 0,
            ) if p.delta else None,
        )
        quotes.append(quote)
    
    return StrategyChainSnapshot(
        underlying=underlying,
        quotes=quotes,
        timestamp=chain.timestamp,
    )


def _build_regime_from_snapshots(
    symbol: str,
    price: PriceSnapshot,
    volatility: VolatilitySnapshot,
    event_snapshot,
) -> RegimeState:
    """Build RegimeState from market data snapshots."""
    from regime.models import ConfidenceBreakdown, RegimeDiagnostics
    
    # Determine vol regime
    if volatility.iv_rank >= 0.70:
        vol_regime = VolatilityRegime.HIGH_IV
    elif volatility.iv_rank >= 0.40:
        vol_regime = VolatilityRegime.NORMAL_IV
    elif volatility.iv_rank >= 0.20:
        vol_regime = VolatilityRegime.LOW_IV
    else:
        vol_regime = VolatilityRegime.LOW_IV
    
    # Determine trend (simplified - would use price data)
    if price.daily_change_pct and price.daily_change_pct > 0.005:
        trend_regime = TrendRegime.TRENDING_UP
    elif price.daily_change_pct and price.daily_change_pct < -0.005:
        trend_regime = TrendRegime.TRENDING_DOWN
    else:
        trend_regime = TrendRegime.RANGE_BOUND
    
    # Event risk
    if event_snapshot:
        event_risk = event_snapshot.event_risk
        # Convert to regime model enum
        if event_risk.value == "avoid_short_premium":
            event_risk = EventRisk.AVOID_SHORT_PREMIUM
        elif event_risk.value == "elevated":
            event_risk = EventRisk.ELEVATED
        else:
            event_risk = EventRisk.NORMAL
    else:
        event_risk = EventRisk.NORMAL
    
    return RegimeState(
        symbol=symbol,
        timestamp=datetime.now(),
        vol_regime=vol_regime,
        trend_regime=trend_regime,
        event_risk=event_risk,
        risk_multipliers={"vol": 1.0, "trend": 1.0, "event": 1.0, "overall": 1.0},
        confidence=ConfidenceBreakdown(
            vol_confidence=0.75,
            trend_confidence=0.70,
            event_confidence=0.80,
            overall_confidence=0.75,
            weights_used={"vol": 0.4, "trend": 0.4, "event": 0.2},
        ),
        diagnostics=RegimeDiagnostics(
            inputs_summary={"source": "market_data_layer"},
            volatility_metrics={"iv_rank": volatility.iv_rank},
            trend_metrics={"daily_change": price.daily_change_pct or 0},
            event_metrics={},
            volatility_reasoning=f"IV Rank {volatility.iv_rank:.1%} -> {vol_regime.value}",
            trend_reasoning=f"Daily change {price.daily_change_pct:.2%}" if price.daily_change_pct else "N/A",
            event_reasoning=f"Event risk: {event_risk.value}",
        ),
    )


def run_volaris_day(config: RunnerConfig) -> RunResult:
    """
    Run the complete VOLARIS daily pipeline.
    
    Args:
        config: Runner configuration
    
    Returns:
        RunResult with all outputs
    """
    result = RunResult(run_date=config.run_date, config=config)
    
    print("=" * 70)
    print(f"VOLARIS Daily Run - {config.run_date}")
    print("=" * 70)
    print(f"Provider: {config.provider_string}")
    print(f"Universe: {', '.join(config.symbols)}")
    print(f"Account Equity: ${config.account_equity:,.2f}")
    print(f"Top N: {config.top_n}")
    print()
    
    # Step 1: Initialize provider(s)
    provider_config = _build_market_data_config(config)
    provider = get_provider(provider_config)
    
    if not provider.is_available:
        result.errors.append(f"Provider(s) {config.provider_string} not available")
        print(f"ERROR: Provider(s) {config.provider_string} not available")
        return result
    
    # Log provider health status
    health = provider.health_check()
    if "providers" in health:
        # MultiProvider - show individual status
        for p_health in health["providers"]:
            status = "OK" if p_health.get("healthy") else "UNAVAILABLE"
            print(f"  [{status}] {p_health.get('provider', 'unknown')}")
    print()
    
    # Step 2: Get event snapshot (global)
    event_snapshot = provider.get_event_snapshot()
    
    # Step 3: Pull market data for each symbol
    print("-" * 70)
    print("MARKET DATA")
    print("-" * 70)
    
    symbol_data: Dict[str, SymbolData] = {}
    
    for symbol in config.symbols:
        data = SymbolData(symbol=symbol)
        
        # Get price and volatility
        data.price = provider.get_price_snapshot(symbol)
        data.volatility = provider.get_volatility_snapshot(symbol)
        
        if not data.price or not data.volatility:
            result.errors.append(f"Failed to get data for {symbol}")
            continue
        
        print(f"{symbol}: ${data.price.spot_price:.2f}, IV={data.volatility.iv_current:.1%}, IVR={data.volatility.iv_rank:.1%}")
        
        # Get expirations in target range
        expirations = provider.get_expirations(symbol)
        target_expirations = [
            exp for exp in expirations
            if config.min_dte <= (exp - date.today()).days <= config.max_dte
        ]
        
        # Get chains for target expirations
        for exp in target_expirations[:3]:  # Limit to 3 expirations
            chain = provider.get_option_chain(symbol, exp)
            if chain:
                data.chains[exp] = chain
        
        # Build regime from snapshots
        data.regime = _build_regime_from_snapshots(
            symbol, data.price, data.volatility, event_snapshot
        )
        data.permission = permission_from_regime(data.regime)
        
        symbol_data[symbol] = data
        result.regimes[symbol] = data.regime
        result.symbols_processed.append(symbol)
    
    print()
    
    # Step 4: Print regime summary
    print("-" * 70)
    print("REGIME SUMMARY")
    print("-" * 70)
    
    for symbol, regime in result.regimes.items():
        print(f"{symbol}: {regime.vol_regime.value} + {regime.trend_regime.value} | Event: {regime.event_risk.value}")
        if symbol in symbol_data:
            perm = symbol_data[symbol].permission
            allowed = [s.value for s in perm.allowed_strategies] if perm else []
            print(f"       Allowed: {', '.join(allowed) if allowed else 'None'}")
    
    print()
    
    # Step 5: Generate candidates for each symbol
    print("-" * 70)
    print("CANDIDATE GENERATION")
    print("-" * 70)
    
    all_candidates: Dict[str, List[StrategyCandidate]] = {
        "iron_condor": [],
        "broken_wing_butterfly": [],
        "calendar_diagonal": [],
        "directional_debit_spread": [],
    }
    
    for symbol, data in symbol_data.items():
        if not data.chains:
            continue
        
        # Convert first chain for strategy engines
        first_exp = sorted(data.chains.keys())[0]
        chain = data.chains[first_exp]
        strategy_chain = _convert_chain_for_strategy(chain, symbol)
        
        # Generate candidates (with error handling)
        # Strategy engines expect: permission_state, chain
        try:
            ic_candidates = generate_iron_condor_candidates(
                data.permission, strategy_chain
            )
            all_candidates["iron_condor"].extend(ic_candidates)
        except Exception as e:
            result.errors.append(f"IC generation failed for {symbol}: {e}")
        
        try:
            bwb_candidates = generate_bwb_candidates(
                data.permission, strategy_chain
            )
            all_candidates["broken_wing_butterfly"].extend(bwb_candidates)
        except Exception as e:
            result.errors.append(f"BWB generation failed for {symbol}: {e}")
        
        try:
            cd_candidates = generate_calendar_diagonal_candidates(
                data.permission, strategy_chain
            )
            all_candidates["calendar_diagonal"].extend(cd_candidates)
        except Exception as e:
            result.errors.append(f"CD generation failed for {symbol}: {e}")
        
        try:
            dd_candidates = generate_directional_debit_candidates(
                data.permission, strategy_chain
            )
            all_candidates["directional_debit_spread"].extend(dd_candidates)
        except Exception as e:
            result.errors.append(f"DD generation failed for {symbol}: {e}")
    
    # Count candidates
    for strategy, candidates in all_candidates.items():
        count = len(candidates)
        result.total_candidates += count
        if count > 0:
            print(f"  {strategy}: {count} candidates")
    
    result.candidates_by_strategy = all_candidates
    print(f"\nTotal candidates: {result.total_candidates}")
    print()
    
    # Step 6: Load open positions
    open_positions = load_open_positions(config.portfolio_file)
    print(f"Open positions loaded: {len(open_positions)}")
    
    # Step 7: Aggregate portfolio
    portfolio = aggregate_portfolio(config.account_equity, open_positions)
    
    print(f"Portfolio risk: ${portfolio.current_open_risk:,.2f} ({portfolio.current_open_risk_pct:.1%})")
    print()
    
    # Step 8: Select top trades
    print("-" * 70)
    print("TOP TRADE RECOMMENDATIONS")
    print("-" * 70)
    
    # Use first symbol's regime/permission as representative
    if result.regimes:
        rep_symbol = list(result.regimes.keys())[0]
        rep_regime = result.regimes[rep_symbol]
        rep_permission = symbol_data[rep_symbol].permission
    else:
        result.errors.append("No regime data available")
        return result
    
    selection_config = SelectionConfig(top_n=config.top_n)
    recommendations = select_top_trades(
        all_candidates,
        rep_regime,
        rep_permission,
        portfolio,
        selection_config,
    )
    
    result.recommendations = recommendations
    
    print(f"\nCandidates evaluated: {recommendations.total_candidates_evaluated}")
    print(f"Approved: {recommendations.approved_count}")
    print(f"Rejections: {recommendations.rejected_summary}")
    print()
    
    for rec in recommendations.recommendations:
        print(f"  #{rec.rank} [{rec.strategy_type}] {rec.underlying}: Score {rec.total_score:.1f}")
        if rec.is_approved:
            print(f"      {rec.contracts} contracts, Max Loss ${rec.sizing_result.total_max_loss:,.2f}")
    
    print()
    
    # Step 9: Build tickets
    print("-" * 70)
    print("TRADE TICKETS")
    print("-" * 70)
    
    tickets = build_tickets(
        list(recommendations.recommendations),
        regime_summary=f"{rep_regime.vol_regime.value} + {rep_regime.trend_regime.value}",
        confidence=rep_regime.confidence.overall_confidence,
    )
    
    result.tickets = tickets
    
    for ticket in tickets:
        print(f"\n{render_ticket_text(ticket)}")
    
    # Step 10: Evaluate management decisions for open positions
    management_decisions = []
    
    if open_positions:
        print("-" * 70)
        print("MANAGEMENT DECISIONS")
        print("-" * 70)
        
        metrics_list = positions_to_metrics(open_positions)
        management_decisions = evaluate_positions(metrics_list, rep_regime, rep_permission)
        
        result.management_decisions = management_decisions
        
        for decision in management_decisions:
            print(f"  [{decision.urgency.value.upper()}] {decision.position_id}: {decision.action.value.upper()}")
            print(f"      {decision.notes[0] if decision.notes else 'No notes'}")
        
        print()
    
    # Step 11: Export files
    if not config.dry_run:
        print("-" * 70)
        print("EXPORTING FILES")
        print("-" * 70)
        
        # Recommendations JSON
        rec_file = config.get_output_file("recommendations.json")
        
        # Build provider string for output
        providers_list = [config.provider]
        if config.additional_providers:
            providers_list.extend(config.additional_providers)
        providers_str = "+".join(providers_list)
        
        rec_data = {
            "run_date": config.run_date.isoformat(),
            "symbols": config.symbols,
            "equity": config.account_equity,
            "providers": providers_str,
            "regimes": {s: r.vol_regime.value for s, r in result.regimes.items()},
            "recommendations": recommendations.to_dict(),
        }
        save_json(rec_data, rec_file)
        result.files_exported.append(str(rec_file))
        print(f"  Saved: {rec_file}")
        
        # Tickets CSV
        if tickets:
            csv_file = config.get_output_file("tickets.csv")
            export_tickets_csv(tickets, csv_file)
            result.files_exported.append(str(csv_file))
            print(f"  Saved: {csv_file}")
        
        # Tickets TXT
        if tickets:
            txt_file = config.get_output_file("tickets.txt")
            ticket_text = "\n\n".join(render_ticket_text(t) for t in tickets)
            save_text(ticket_text, txt_file)
            result.files_exported.append(str(txt_file))
            print(f"  Saved: {txt_file}")
        
        # Management JSON
        if management_decisions:
            mgmt_file = config.get_output_file("management.json")
            mgmt_data = {
                "run_date": config.run_date.isoformat(),
                "decisions": [d.to_dict() for d in management_decisions],
            }
            save_json(mgmt_data, mgmt_file)
            result.files_exported.append(str(mgmt_file))
            print(f"  Saved: {mgmt_file}")
        
        print()
    
    # Summary
    print("=" * 70)
    print("RUN COMPLETE")
    print("=" * 70)
    print(f"Symbols processed: {len(result.symbols_processed)}")
    print(f"Candidates generated: {result.total_candidates}")
    print(f"Recommendations: {recommendations.approved_count}")
    print(f"Tickets generated: {len(tickets)}")
    print(f"Management decisions: {len(management_decisions)}")
    print(f"Files exported: {len(result.files_exported)}")
    
    if result.errors:
        print(f"\nErrors: {len(result.errors)}")
        for err in result.errors[:5]:
            print(f"  - {err}")
    
    return result
