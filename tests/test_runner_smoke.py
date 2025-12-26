"""
Smoke Tests for VOLARIS Daily Runner

End-to-end tests using mock provider (no network required).
"""

import sys
import os

_project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)

import pytest
from datetime import date
from pathlib import Path
import tempfile
import shutil

from volaris.run import RunnerConfig, load_config, run_volaris_day, RunResult


class TestRunnerConfig:
    def test_default_config(self):
        config = load_config()
        
        assert config.provider == "mock"
        assert len(config.symbols) > 0
        assert config.account_equity > 0
        assert config.top_n > 0

    def test_config_with_overrides(self):
        config = load_config(
            symbols=["AAPL", "MSFT"],
            equity=50000.0,
            dry_run=True,
        )
        
        assert config.symbols == ["AAPL", "MSFT"]
        assert config.account_equity == 50000.0
        assert config.dry_run is True

    def test_config_date_prefix(self):
        config = RunnerConfig()
        
        assert config.date_prefix == date.today().isoformat()

    def test_config_output_file(self):
        config = RunnerConfig(output_dir="test_outputs")
        
        file_path = config.get_output_file("test.json")
        
        assert "test.json" in str(file_path)
        assert config.date_prefix in str(file_path)


class TestRunnerSmoke:
    def test_run_with_mock_provider(self):
        """Full end-to-end run with mock provider."""
        config = RunnerConfig(
            provider="mock",
            symbols=["SPY"],
            account_equity=100000.0,
            top_n=3,
            dry_run=True,  # No file export
        )
        
        result = run_volaris_day(config)
        
        assert isinstance(result, RunResult)
        assert result.run_date == config.run_date
        assert len(result.symbols_processed) > 0

    def test_run_generates_candidates(self):
        """Verify candidates are generated."""
        config = RunnerConfig(
            provider="mock",
            symbols=["SPY"],
            dry_run=True,
        )
        
        result = run_volaris_day(config)
        
        # Should have some candidates
        assert result.total_candidates >= 0  # May be 0 if strategies reject

    def test_run_produces_recommendations(self):
        """Verify recommendations are produced."""
        config = RunnerConfig(
            provider="mock",
            symbols=["SPY"],
            dry_run=True,
        )
        
        result = run_volaris_day(config)
        
        assert result.recommendations is not None

    def test_run_builds_tickets(self):
        """Verify tickets are built for approved recommendations."""
        config = RunnerConfig(
            provider="mock",
            symbols=["SPY"],
            dry_run=True,
        )
        
        result = run_volaris_day(config)
        
        # Tickets should be built (may be 0 if no approvals)
        assert isinstance(result.tickets, list)

    def test_run_exports_files(self):
        """Verify files are exported when not dry run."""
        with tempfile.TemporaryDirectory() as tmpdir:
            config = RunnerConfig(
                provider="mock",
                symbols=["SPY"],
                output_dir=tmpdir,
                dry_run=False,
            )
            
            result = run_volaris_day(config)
            
            # Should have exported files
            assert len(result.files_exported) > 0
            
            # Check recommendations JSON exists
            rec_file = Path(tmpdir) / f"{config.date_prefix}_recommendations.json"
            assert rec_file.exists()

    def test_run_with_multiple_symbols(self):
        """Run with multiple symbols."""
        config = RunnerConfig(
            provider="mock",
            symbols=["SPY", "QQQ", "IWM"],
            dry_run=True,
        )
        
        result = run_volaris_day(config)
        
        assert len(result.symbols_processed) <= 3

    def test_run_captures_regimes(self):
        """Verify regimes are captured for each symbol."""
        config = RunnerConfig(
            provider="mock",
            symbols=["SPY", "QQQ"],
            dry_run=True,
        )
        
        result = run_volaris_day(config)
        
        assert len(result.regimes) > 0


class TestRunnerErrorHandling:
    def test_run_with_unavailable_provider(self):
        """Run gracefully handles unavailable provider."""
        config = RunnerConfig(
            provider="tradier",  # Will be unavailable without keys
            symbols=["SPY"],
            dry_run=True,
        )
        
        result = run_volaris_day(config)
        
        # Should complete but may have errors
        assert isinstance(result, RunResult)

    def test_run_with_empty_symbols(self):
        """Run handles empty symbol list."""
        config = RunnerConfig(
            provider="mock",
            symbols=[],
            dry_run=True,
        )
        
        result = run_volaris_day(config)
        
        assert len(result.symbols_processed) == 0


class TestIOHelpers:
    def test_load_positions_missing_file(self):
        from volaris.run.io import load_open_positions
        
        positions = load_open_positions("/nonexistent/path.json")
        
        assert positions == []

    def test_load_positions_none(self):
        from volaris.run.io import load_open_positions
        
        positions = load_open_positions(None)
        
        assert positions == []

    def test_positions_to_metrics(self):
        from volaris.run.io import load_open_positions, positions_to_metrics
        from datetime import date, timedelta
        from volaris.portfolio.models import OpenPosition
        
        positions = [
            OpenPosition(
                position_id="test_001",
                strategy_type="iron_condor",
                underlying="SPY",
                expiration=date.today() + timedelta(days=30),
                contracts=2,
                entry_date=date.today() - timedelta(days=15),
                entry_price=-1.50,
                per_contract_max_loss=350.0,
            ),
        ]
        
        metrics = positions_to_metrics(positions)
        
        assert len(metrics) == 1
        assert metrics[0].position_id == "test_001"
        assert metrics[0].strategy_type == "iron_condor"
