"""
Runner Configuration

Parses environment variables and provides configuration for the daily runner.
"""

import os
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import List, Optional


@dataclass
class RunnerConfig:
    """Configuration for the VOLARIS daily runner."""
    
    # Market data
    provider: str = "mock"
    """Primary market data provider."""
    
    additional_providers: List[str] = field(default_factory=list)
    """Additional providers for cross-validation."""
    
    tradier_sandbox: bool = True
    """Use Tradier sandbox environment."""
    
    # Universe
    symbols: List[str] = field(default_factory=lambda: ["SPY", "QQQ", "IWM"])
    """Symbols to analyze."""
    
    # Portfolio
    account_equity: float = 75000.0
    """Account equity for sizing."""
    
    portfolio_file: Optional[str] = None
    """Path to open positions JSON file."""
    
    # Selection
    top_n: int = 3
    """Number of top recommendations to return."""
    
    # Output
    output_dir: str = "outputs"
    """Directory for output files."""
    
    # Run options
    dry_run: bool = False
    """If True, print only, no file export."""
    
    run_date: date = field(default_factory=date.today)
    """Date for the run (used in filenames)."""
    
    # Strategy generation
    min_dte: int = 30
    """Minimum DTE for candidate generation."""
    
    max_dte: int = 60
    """Maximum DTE for candidate generation."""
    
    @property
    def output_path(self) -> Path:
        """Get output directory as Path."""
        return Path(self.output_dir)
    
    @property
    def date_prefix(self) -> str:
        """Get date prefix for output files."""
        return self.run_date.isoformat()
    
    @property
    def all_providers(self) -> List[str]:
        """Get all configured providers (primary + additional)."""
        return [self.provider] + self.additional_providers
    
    @property
    def provider_string(self) -> str:
        """Get provider configuration as string (for display)."""
        return "+".join(self.all_providers)
    
    def get_output_file(self, suffix: str) -> Path:
        """Get full output file path with date prefix."""
        return self.output_path / f"{self.date_prefix}_{suffix}"


def _parse_provider_string(provider_str: str) -> tuple:
    """
    Parse provider string into primary and additional providers.
    
    Supports:
        - Single: "yahoo" -> ("yahoo", [])
        - Combined: "yahoo+tradier+public" -> ("yahoo", ["tradier", "public"])
    
    Returns:
        (primary_provider, additional_providers_list)
    """
    if "+" in provider_str:
        parts = [p.strip().lower() for p in provider_str.split("+") if p.strip()]
        if parts:
            return parts[0], parts[1:]
        return "mock", []
    return provider_str.strip().lower(), []


def load_config(
    symbols: Optional[List[str]] = None,
    equity: Optional[float] = None,
    output_dir: Optional[str] = None,
    dry_run: bool = False,
) -> RunnerConfig:
    """
    Load configuration from environment variables with optional overrides.
    
    Environment variables:
        MARKET_DATA_PROVIDER: Provider or combination (yahoo+tradier+public)
        TRADIER_SANDBOX: true|false - use sandbox environment (default: true)
        VOLARIS_UNIVERSE: comma-separated symbols (default: SPY,QQQ,IWM)
        VOLARIS_TOP_N: number of recommendations (default: 3)
        VOLARIS_ACCOUNT_EQUITY: account equity (default: 75000)
        VOLARIS_PORTFOLIO_FILE: path to open positions JSON
        VOLARIS_OUTPUT_DIR: output directory (default: outputs)
    
    Args:
        symbols: Override symbols list
        equity: Override account equity
        output_dir: Override output directory
        dry_run: If True, no file export
    
    Returns:
        RunnerConfig with merged settings
    """
    # Parse provider string (supports combinations like yahoo+tradier+public)
    provider_str = os.environ.get("MARKET_DATA_PROVIDER", "mock")
    primary_provider, additional_providers = _parse_provider_string(provider_str)
    
    # Tradier sandbox mode
    tradier_sandbox = os.environ.get("TRADIER_SANDBOX", "true").lower() == "true"
    
    # Parse other environment variables
    env_symbols = os.environ.get("VOLARIS_UNIVERSE", "SPY,QQQ,IWM")
    env_symbol_list = [s.strip().upper() for s in env_symbols.split(",") if s.strip()]
    
    env_top_n = int(os.environ.get("VOLARIS_TOP_N", "3"))
    env_equity = float(os.environ.get("VOLARIS_ACCOUNT_EQUITY", "75000"))
    env_portfolio = os.environ.get("VOLARIS_PORTFOLIO_FILE")
    env_output = os.environ.get("VOLARIS_OUTPUT_DIR", "outputs")
    
    # Apply overrides
    final_symbols = symbols if symbols is not None else env_symbol_list
    final_equity = equity if equity is not None else env_equity
    final_output = output_dir if output_dir is not None else env_output
    
    return RunnerConfig(
        provider=primary_provider,
        additional_providers=additional_providers,
        tradier_sandbox=tradier_sandbox,
        symbols=final_symbols,
        account_equity=final_equity,
        portfolio_file=env_portfolio,
        top_n=env_top_n,
        output_dir=final_output,
        dry_run=dry_run,
    )
