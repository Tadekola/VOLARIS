"""
Unit Tests for UI Loader

Tests file discovery, parsing, and error handling.
"""

import sys
import os
import json
import tempfile
from datetime import date
from pathlib import Path

_project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)

import pytest

from volaris.ui.models import UIConfig
from volaris.ui.loader import OutputLoader


class TestOutputLoaderInit:
    def test_default_config(self):
        loader = OutputLoader()
        assert loader.config.outputs_dir == "outputs"
        assert loader.config.data_dir == "data"

    def test_custom_config(self):
        config = UIConfig(outputs_dir="custom_outputs", data_dir="custom_data")
        loader = OutputLoader(config)
        assert loader.config.outputs_dir == "custom_outputs"


class TestDateDiscovery:
    def test_get_available_dates_empty_dir(self, tmp_path):
        config = UIConfig(outputs_dir=str(tmp_path))
        loader = OutputLoader(config)
        
        dates = loader.get_available_dates()
        assert dates == []

    def test_get_available_dates_with_files(self, tmp_path):
        # Create test files
        (tmp_path / "2025-12-26_recommendations.json").write_text("{}")
        (tmp_path / "2025-12-25_recommendations.json").write_text("{}")
        (tmp_path / "2025-12-24_recommendations.json").write_text("{}")
        
        config = UIConfig(outputs_dir=str(tmp_path))
        loader = OutputLoader(config)
        
        dates = loader.get_available_dates()
        
        assert len(dates) == 3
        assert dates[0] == date(2025, 12, 26)  # Newest first
        assert dates[1] == date(2025, 12, 25)
        assert dates[2] == date(2025, 12, 24)

    def test_get_available_dates_ignores_invalid(self, tmp_path):
        # Create valid and invalid files
        (tmp_path / "2025-12-26_recommendations.json").write_text("{}")
        (tmp_path / "invalid_recommendations.json").write_text("{}")
        (tmp_path / "not-a-date_recommendations.json").write_text("{}")
        
        config = UIConfig(outputs_dir=str(tmp_path))
        loader = OutputLoader(config)
        
        dates = loader.get_available_dates()
        
        assert len(dates) == 1
        assert dates[0] == date(2025, 12, 26)

    def test_get_latest_date(self, tmp_path):
        (tmp_path / "2025-12-26_recommendations.json").write_text("{}")
        (tmp_path / "2025-12-25_recommendations.json").write_text("{}")
        
        config = UIConfig(outputs_dir=str(tmp_path))
        loader = OutputLoader(config)
        
        latest = loader.get_latest_date()
        assert latest == date(2025, 12, 26)

    def test_get_latest_date_empty(self, tmp_path):
        config = UIConfig(outputs_dir=str(tmp_path))
        loader = OutputLoader(config)
        
        latest = loader.get_latest_date()
        assert latest is None


class TestRunSummaryLoading:
    def test_load_run_summary_missing_file(self, tmp_path):
        config = UIConfig(outputs_dir=str(tmp_path))
        loader = OutputLoader(config)
        
        summary = loader.load_run_summary(date(2025, 12, 26))
        
        assert summary.run_date == date(2025, 12, 26)
        assert summary.has_recommendations is False
        assert summary.recommendations == []

    def test_load_run_summary_basic(self, tmp_path):
        rec_data = {
            "run_date": "2025-12-26",
            "symbols": ["SPY", "QQQ"],
            "equity": 75000,
            "regimes": {"SPY": "normal_iv"},
            "recommendations": {
                "total_candidates_evaluated": 10,
                "approved_count": 3,
                "rejected_summary": "delta_out_of_range: 7",
                "recommendations": [
                    {
                        "rank": 1,
                        "strategy_type": "iron_condor",
                        "underlying": "SPY",
                        "total_score": 85.5,
                        "contracts": 2,
                        "is_approved": True,
                    }
                ]
            }
        }
        
        (tmp_path / "2025-12-26_recommendations.json").write_text(json.dumps(rec_data))
        
        config = UIConfig(outputs_dir=str(tmp_path))
        loader = OutputLoader(config)
        
        summary = loader.load_run_summary(date(2025, 12, 26))
        
        assert summary.has_recommendations is True
        assert summary.symbols == ["SPY", "QQQ"]
        assert summary.equity == 75000
        assert summary.total_candidates == 10
        assert summary.approved_count == 3
        assert len(summary.recommendations) == 1
        assert summary.recommendations[0].score == 85.5

    def test_load_run_summary_invalid_json(self, tmp_path):
        (tmp_path / "2025-12-26_recommendations.json").write_text("not valid json")
        
        config = UIConfig(outputs_dir=str(tmp_path))
        loader = OutputLoader(config)
        
        summary = loader.load_run_summary(date(2025, 12, 26))
        
        # Should not crash, just return empty
        assert summary.has_recommendations is False


class TestTicketParsing:
    def test_parse_tickets_text(self, tmp_path):
        ticket_text = """
========================================
TRADE TICKET: IC_SPY_20260130_abc123
========================================
Generated: 2025-12-26
Underlying: SPY
Strategy: IRON_CONDOR
Expiration: 2026-01-30 (35 DTE)

----------------------------------------
ENTER ORDER
----------------------------------------
BUY 2 PUT $440
SELL 2 PUT $445
SELL 2 CALL $460
BUY 2 CALL $465

----------------------------------------
PRICE GUIDANCE
----------------------------------------
Target Limit: $2.50 credit
Max Profit: $500
Max Loss: $500
"""
        
        (tmp_path / "2025-12-26_tickets.txt").write_text(ticket_text)
        (tmp_path / "2025-12-26_recommendations.json").write_text("{}")
        
        config = UIConfig(outputs_dir=str(tmp_path))
        loader = OutputLoader(config)
        
        summary = loader.load_run_summary(date(2025, 12, 26))
        
        assert summary.has_tickets is True
        assert len(summary.tickets) == 1
        assert summary.tickets[0].ticket_id == "IC_SPY_20260130_abc123"
        assert summary.tickets[0].underlying == "SPY"
        assert summary.tickets[0].strategy == "IRON_CONDOR"


class TestManagementParsing:
    def test_parse_management(self, tmp_path):
        mgmt_data = {
            "run_date": "2025-12-26",
            "decisions": [
                {
                    "position_id": "IC_SPY_20250110",
                    "action": "force_exit",
                    "urgency": "force_exit",
                    "notes": ["Breached stop loss"],
                    "current_pnl_pct": -0.75,
                    "days_held": 15,
                },
                {
                    "position_id": "BWB_QQQ_20250117",
                    "action": "take_profit",
                    "urgency": "take_profit",
                    "notes": ["At 55% profit target"],
                    "current_pnl_pct": 0.55,
                    "days_held": 10,
                }
            ]
        }
        
        (tmp_path / "2025-12-26_management.json").write_text(json.dumps(mgmt_data))
        (tmp_path / "2025-12-26_recommendations.json").write_text("{}")
        
        config = UIConfig(outputs_dir=str(tmp_path))
        loader = OutputLoader(config)
        
        summary = loader.load_run_summary(date(2025, 12, 26))
        
        assert summary.has_management is True
        assert len(summary.management_decisions) == 2
        assert summary.management_decisions[0].action == "FORCE_EXIT"
        assert summary.management_decisions[0].urgency == "FORCE_EXIT"
        assert summary.management_decisions[1].action == "TAKE_PROFIT"


class TestPortfolioLoading:
    def test_load_portfolio_missing(self, tmp_path):
        config = UIConfig(data_dir=str(tmp_path))
        loader = OutputLoader(config)
        
        portfolio = loader.load_portfolio()
        
        assert portfolio.total_positions == 0

    def test_load_portfolio_basic(self, tmp_path):
        positions_data = [
            {
                "position_id": "IC_SPY_001",
                "symbol": "SPY",
                "strategy_type": "iron_condor",
                "max_loss": 500,
                "delta": -5,
                "theta": 10,
                "vega": -20,
            },
            {
                "position_id": "BWB_QQQ_001",
                "symbol": "QQQ",
                "strategy_type": "broken_wing_butterfly",
                "max_loss": 400,
                "delta": 3,
                "theta": 8,
                "vega": -15,
            }
        ]
        
        (tmp_path / "open_positions.json").write_text(json.dumps(positions_data))
        
        config = UIConfig(data_dir=str(tmp_path))
        loader = OutputLoader(config)
        
        portfolio = loader.load_portfolio()
        
        assert portfolio.total_positions == 2
        assert portfolio.total_risk == 900
        assert portfolio.by_strategy["iron_condor"] == 1
        assert portfolio.by_strategy["broken_wing_butterfly"] == 1
        assert portfolio.total_delta == -2
        assert portfolio.total_theta == 18

    def test_load_portfolio_concentration_warning(self, tmp_path):
        positions_data = [
            {"position_id": "1", "symbol": "SPY", "max_loss": 800},
            {"position_id": "2", "symbol": "QQQ", "max_loss": 200},
        ]
        
        (tmp_path / "open_positions.json").write_text(json.dumps(positions_data))
        
        config = UIConfig(data_dir=str(tmp_path))
        loader = OutputLoader(config)
        
        portfolio = loader.load_portfolio()
        
        # SPY is 80% of risk, should trigger warning
        assert len(portfolio.concentration_warnings) == 1
        assert "SPY" in portfolio.concentration_warnings[0]


class TestHistoryLoading:
    def test_load_history(self, tmp_path):
        # Create multiple run files
        for i, d in enumerate(["2025-12-24", "2025-12-25", "2025-12-26"]):
            rec_data = {
                "recommendations": {
                    "total_candidates_evaluated": 10 + i,
                    "approved_count": 2 + i,
                }
            }
            (tmp_path / f"{d}_recommendations.json").write_text(json.dumps(rec_data))
        
        config = UIConfig(outputs_dir=str(tmp_path))
        loader = OutputLoader(config)
        
        history = loader.load_history()
        
        assert len(history) == 3
        # Should be in chronological order (oldest first)
        assert history[0].run_date == date(2025, 12, 24)
        assert history[2].run_date == date(2025, 12, 26)
        assert history[0].candidates == 10
        assert history[2].candidates == 12


class TestFilePaths:
    def test_get_tickets_csv_path_exists(self, tmp_path):
        (tmp_path / "2025-12-26_tickets.csv").write_text("test")
        
        config = UIConfig(outputs_dir=str(tmp_path))
        loader = OutputLoader(config)
        
        path = loader.get_tickets_csv_path(date(2025, 12, 26))
        assert path is not None
        assert path.exists()

    def test_get_tickets_csv_path_missing(self, tmp_path):
        config = UIConfig(outputs_dir=str(tmp_path))
        loader = OutputLoader(config)
        
        path = loader.get_tickets_csv_path(date(2025, 12, 26))
        assert path is None


class TestMissingFieldHandling:
    def test_handles_missing_fields_gracefully(self, tmp_path):
        # Minimal data with missing fields
        rec_data = {
            "recommendations": {
                "recommendations": [
                    {"rank": 1}  # Missing most fields
                ]
            }
        }
        
        (tmp_path / "2025-12-26_recommendations.json").write_text(json.dumps(rec_data))
        
        config = UIConfig(outputs_dir=str(tmp_path))
        loader = OutputLoader(config)
        
        summary = loader.load_run_summary(date(2025, 12, 26))
        
        # Should not crash
        assert len(summary.recommendations) == 1
        assert summary.recommendations[0].rank == 1
        assert summary.recommendations[0].score == 0.0  # Default
        assert summary.recommendations[0].underlying == ""  # Default
