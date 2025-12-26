"""
Unit Tests for Trade Ticket System

Tests cover ticket building, rendering, and CSV export.
"""

import sys
import os

_project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)

import pytest
from datetime import date, datetime, timedelta
from io import StringIO

from regime.models import (
    RegimeState,
    VolatilityRegime,
    TrendRegime,
    EventRisk,
    ConfidenceBreakdown,
    RegimeDiagnostics,
)
from volaris.permissions import permission_from_regime
from volaris.strategies.iron_condor.models import (
    OptionType,
    GreeksSnapshot,
    StrategyCandidate,
    StrategyDiagnostics,
)
from volaris.sizing.models import PortfolioSnapshot, SizedTradeIntent, SizingDiagnostics
from volaris.selection.models import TradeRecommendation, ScoreBreakdown
from volaris.tickets import (
    TradeTicket,
    TicketLeg,
    PriceGuidance,
    RiskSummary,
    ManagementPlan,
    TicketContext,
    TicketConfig,
    DEFAULT_TICKET_CONFIG,
    build_ticket,
    build_tickets,
    render_ticket_text,
    export_tickets_csv,
)
from volaris.tickets.models import LegAction, OptionSide, generate_ticket_id


def make_mock_candidate(
    strategy_type: str = "iron_condor",
    max_loss: float = 5.0,
    max_profit: float = 2.0,
    underlying: str = "SPY",
) -> StrategyCandidate:
    expiration = date.today() + timedelta(days=45)
    
    diagnostics = StrategyDiagnostics(
        construction_method="test",
        short_put_selection="test",
        short_call_selection="test",
        wing_width_rationale="test",
        regime_adjustments=(),
        warnings=(),
        rejection_reason=None,
    )
    
    return StrategyCandidate(
        strategy_type=strategy_type,
        underlying=underlying,
        expiration=expiration,
        legs=(),
        max_profit=max_profit,
        max_loss=max_loss,
        breakeven_low=440,
        breakeven_high=460,
        probability_of_profit=0.65,
        greeks=GreeksSnapshot(delta=0.0, gamma=0.0, theta=0.05, vega=-0.02),
        diagnostics=diagnostics,
    )


def make_sized_intent(
    contracts: int = 3,
    max_loss: float = 500.0,
) -> SizedTradeIntent:
    diagnostics = SizingDiagnostics(
        base_risk_pct=0.015,
        adjusted_risk_pct=0.015,
        allowed_risk_dollars=1500.0,
        per_contract_risk=max_loss,
        raw_contracts=3.0,
        regime_adjustment_applied=False,
        regime_multiplier=1.0,
        confidence_reduction_applied=False,
        portfolio_cap_binding=False,
        bucket_cap_binding=False,
        warnings=(),
    )
    
    return SizedTradeIntent(
        strategy_type="iron_condor",
        candidate_id="test_candidate",
        underlying="SPY",
        contracts=contracts,
        per_contract_max_loss=max_loss,
        total_max_loss=contracts * max_loss,
        percent_of_equity=0.015,
        risk_bucket="iron_condor",
        diagnostics=diagnostics,
    )


def make_recommendation(
    candidate: StrategyCandidate = None,
    sized_intent: SizedTradeIntent = None,
) -> TradeRecommendation:
    if candidate is None:
        candidate = make_mock_candidate()
    if sized_intent is None:
        sized_intent = make_sized_intent()
    
    breakdown = ScoreBreakdown(
        regime_alignment=100.0,
        risk_budget_fit=80.0,
        return_on_risk=70.0,
        diversification=75.0,
        liquidity=50.0,
        event_risk_penalty=0.0,
        concentration_penalty=0.0,
        vega_concentration_penalty=0.0,
    )
    
    return TradeRecommendation(
        candidate=candidate,
        sizing_result=sized_intent,
        total_score=82.5,
        score_breakdown=breakdown,
        reasons=("Test reason",),
        warnings=(),
        rank=1,
    )


class TestTicketModels:
    def test_ticket_leg_creation(self):
        leg = TicketLeg(
            action=LegAction.SELL,
            quantity=3,
            option_type=OptionSide.PUT,
            strike=440.0,
            expiration=date.today() + timedelta(days=45),
        )
        
        assert leg.action == LegAction.SELL
        assert leg.quantity == 3
        assert leg.option_type == OptionSide.PUT
        assert leg.strike == 440.0

    def test_ticket_leg_to_dict(self):
        leg = TicketLeg(
            action=LegAction.BUY,
            quantity=2,
            option_type=OptionSide.CALL,
            strike=460.0,
            expiration=date.today() + timedelta(days=45),
        )
        
        d = leg.to_dict()
        
        assert d["action"] == "BUY"
        assert d["quantity"] == 2
        assert d["option_type"] == "CALL"

    def test_price_guidance_creation(self):
        pg = PriceGuidance(
            target_limit=1.50,
            mid_price=1.50,
            conservative_limit=1.42,
            is_credit=True,
            haircut_pct=0.05,
        )
        
        assert pg.target_limit == 1.50
        assert pg.is_credit
        assert pg.haircut_pct == 0.05

    def test_risk_summary_creation(self):
        rs = RiskSummary(
            max_profit=450.0,
            max_loss=1050.0,
            breakeven_low=433.5,
            breakeven_high=466.5,
            pop_estimate=0.65,
            contracts=3,
        )
        
        assert rs.max_profit == 450.0
        assert rs.max_loss == 1050.0
        assert rs.contracts == 3

    def test_generate_ticket_id(self):
        ticket_id = generate_ticket_id(
            underlying="SPY",
            strategy_type="iron_condor",
            expiration=date(2026, 2, 8),
            timestamp=datetime(2025, 12, 25, 12, 0, 0),
        )
        
        assert "SPY" in ticket_id
        assert "20260208" in ticket_id
        assert len(ticket_id) > 10


class TestTicketBuilder:
    def test_build_ticket_from_recommendation(self):
        rec = make_recommendation()
        
        ticket = build_ticket(rec, regime_summary="HIGH_IV + RANGE_BOUND", confidence=0.80)
        
        assert ticket is not None
        assert isinstance(ticket, TradeTicket)
        assert ticket.underlying == "SPY"
        assert ticket.strategy_type == "iron_condor"

    def test_build_ticket_returns_none_for_rejected(self):
        candidate = make_mock_candidate()
        
        from volaris.sizing.models import SizingRejection, RejectionReason
        rejection = SizingRejection(
            strategy_type="iron_condor",
            candidate_id="test",
            reason=RejectionReason.INSUFFICIENT_RISK_BUDGET,
            reason_details="Test rejection",
            requested_risk=1000.0,
            available_capacity=500.0,
        )
        
        rec = TradeRecommendation(
            candidate=candidate,
            sizing_result=rejection,
            total_score=0.0,
            score_breakdown=ScoreBreakdown(0, 0, 0, 0, 0, 0, 0, 0),
            reasons=(),
            warnings=(),
        )
        
        ticket = build_ticket(rec)
        
        assert ticket is None

    def test_build_multiple_tickets(self):
        recs = [
            make_recommendation(),
            make_recommendation(),
        ]
        
        tickets = build_tickets(recs, regime_summary="TEST", confidence=0.8)
        
        assert len(tickets) == 2

    def test_ticket_has_management_plan(self):
        rec = make_recommendation()
        ticket = build_ticket(rec)
        
        assert ticket.management_plan is not None
        assert "profit" in ticket.management_plan.profit_target_rule.lower()
        assert "loss" in ticket.management_plan.loss_cut_rule.lower()


class TestTicketRendering:
    def test_render_ticket_text(self):
        rec = make_recommendation()
        ticket = build_ticket(rec, regime_summary="HIGH_IV + RANGE_BOUND", confidence=0.80)
        
        text = render_ticket_text(ticket)
        
        assert "TRADE TICKET" in text
        assert "SPY" in text
        assert "IRON_CONDOR" in text
        assert "ENTER ORDER" in text
        assert "PRICE GUIDANCE" in text
        assert "RISK SUMMARY" in text
        assert "MANAGEMENT PLAN" in text

    def test_render_includes_warnings_section(self):
        candidate = make_mock_candidate()
        sized = make_sized_intent()
        sized_with_warning = SizedTradeIntent(
            strategy_type=sized.strategy_type,
            candidate_id=sized.candidate_id,
            underlying=sized.underlying,
            contracts=sized.contracts,
            per_contract_max_loss=sized.per_contract_max_loss,
            total_max_loss=sized.total_max_loss,
            percent_of_equity=sized.percent_of_equity,
            risk_bucket=sized.risk_bucket,
            diagnostics=SizingDiagnostics(
                base_risk_pct=0.015,
                adjusted_risk_pct=0.015,
                allowed_risk_dollars=1500.0,
                per_contract_risk=500.0,
                raw_contracts=3.0,
                regime_adjustment_applied=False,
                regime_multiplier=1.0,
                confidence_reduction_applied=True,  # This will add a warning
                portfolio_cap_binding=False,
                bucket_cap_binding=False,
                warnings=(),
            ),
        )
        
        rec = TradeRecommendation(
            candidate=candidate,
            sizing_result=sized_with_warning,
            total_score=75.0,
            score_breakdown=ScoreBreakdown(80, 70, 60, 50, 40, 0, 0, 0),
            reasons=(),
            warnings=("Test warning",),
            rank=1,
        )
        
        ticket = build_ticket(rec)
        text = render_ticket_text(ticket)
        
        assert "Warnings" in text

    def test_render_is_copy_paste_friendly(self):
        rec = make_recommendation()
        ticket = build_ticket(rec)
        
        text = render_ticket_text(ticket)
        
        # Should have clear section separators
        assert "---" in text or "===" in text
        # Should be readable line by line
        lines = text.split("\n")
        assert all(len(line) <= 100 for line in lines)


class TestCSVExport:
    def test_export_to_csv_string(self):
        rec = make_recommendation()
        ticket = build_ticket(rec)
        
        csv_str = export_tickets_csv([ticket])
        
        assert "ticket_id" in csv_str
        assert "underlying" in csv_str
        assert "SPY" in csv_str

    def test_export_multiple_tickets(self):
        tickets = [
            build_ticket(make_recommendation()),
            build_ticket(make_recommendation()),
        ]
        
        csv_str = export_tickets_csv(tickets)
        
        # Header + 2 data rows
        lines = csv_str.strip().split("\n")
        assert len(lines) == 3

    def test_export_to_file_like_object(self):
        rec = make_recommendation()
        ticket = build_ticket(rec)
        
        buffer = StringIO()
        export_tickets_csv([ticket], buffer)
        
        buffer.seek(0)
        content = buffer.read()
        
        assert "ticket_id" in content

    def test_csv_has_required_columns(self):
        rec = make_recommendation()
        ticket = build_ticket(rec)
        
        csv_str = export_tickets_csv([ticket])
        header = csv_str.split("\n")[0]
        
        required_columns = [
            "ticket_id",
            "underlying",
            "strategy_type",
            "expiration",
            "contracts",
            "target_limit",
            "max_loss",
            "max_profit",
            "regime",
            "score",
        ]
        
        for col in required_columns:
            assert col in header

    def test_empty_tickets_returns_empty(self):
        csv_str = export_tickets_csv([])
        
        assert csv_str == ""


class TestTicketSerialization:
    def test_ticket_to_dict(self):
        rec = make_recommendation()
        ticket = build_ticket(rec)
        
        d = ticket.to_dict()
        
        assert "ticket_id" in d
        assert "underlying" in d
        assert "strategy_type" in d
        assert "price_guidance" in d
        assert "risk_summary" in d
        assert "management_plan" in d

    def test_ticket_to_csv_row(self):
        rec = make_recommendation()
        ticket = build_ticket(rec)
        
        row = ticket.to_csv_row()
        
        assert "ticket_id" in row
        assert "underlying" in row
        assert row["underlying"] == "SPY"
