"""
VOLARIS CLI Entry Point

Run the daily VOLARIS pipeline from the command line.

Usage:
    python -m volaris.run.cli
    python -m volaris.run.cli --symbols SPY,QQQ
    python -m volaris.run.cli --equity 100000
    python -m volaris.run.cli --dry-run

IMPORTANT:
    This CLI loads configuration from .env file using python-dotenv.
    Ensure .env exists in the project root or volaris/ directory.
"""

import argparse
import sys
import os
from datetime import datetime
from pathlib import Path

_project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)


# =============================================================================
# STEP 1: LOAD ENVIRONMENT VARIABLES FROM .env (BEFORE ANY IMPORTS)
# =============================================================================

def _load_dotenv() -> bool:
    """
    Load .env file using python-dotenv.
    
    Returns True if successful, False if dotenv unavailable.
    Searches: ./volaris/.env, ./.env, project root .env
    """
    try:
        from dotenv import load_dotenv
    except ImportError:
        return False
    
    # Search locations in priority order
    search_paths = [
        Path(__file__).parent.parent / ".env",  # volaris/.env
        Path(__file__).parent.parent.parent / ".env",  # project root .env
        Path.cwd() / ".env",  # current directory .env
    ]
    
    for env_path in search_paths:
        if env_path.exists():
            load_dotenv(env_path, override=False)  # Don't override explicit env vars
            return True
    
    # No .env found, but dotenv is available
    load_dotenv()  # Will look in standard locations
    return True


# Load .env IMMEDIATELY before any provider imports
_DOTENV_LOADED = _load_dotenv()


# =============================================================================
# IMPORTS (after dotenv loaded)
# =============================================================================

from volaris.run.config import load_config
from volaris.run.runner import run_volaris_day


# =============================================================================
# VALID PROVIDERS
# =============================================================================

VALID_PROVIDERS = {"mock", "csv", "tradier", "yahoo", "public"}
REAL_PROVIDERS = {"tradier", "yahoo", "public"}  # Non-mock providers


def _print_banner(text: str, char: str = "!", width: int = 70) -> None:
    """Print a high-visibility banner."""
    border = char * width
    padding = char + " " * (width - 2) + char
    centered = char + text.center(width - 2) + char
    print(border)
    print(padding)
    print(centered)
    print(padding)
    print(border)


def _validate_provider_string(provider_str: str) -> tuple:
    """
    Validate and parse provider string.
    
    Supports:
        - Single: mock, csv, tradier, yahoo, public
        - Combined: yahoo+tradier, yahoo+tradier+public
    
    Returns:
        (providers_list, warnings, errors)
    """
    providers = []
    warnings = []
    errors = []
    
    if "+" in provider_str:
        parts = [p.strip().lower() for p in provider_str.split("+")]
    else:
        parts = [provider_str.strip().lower()]
    
    for part in parts:
        if not part:
            continue
        if part in VALID_PROVIDERS:
            providers.append(part)
        else:
            errors.append(f"Unknown provider '{part}' - valid: {', '.join(sorted(VALID_PROVIDERS))}")
    
    # Check for mock mixed with real providers
    if "mock" in providers and len(providers) > 1:
        warnings.append("MOCK provider mixed with real providers - mock data may contaminate results")
    
    return providers, warnings, errors


def _check_provider_credentials() -> dict:
    """
    Check which providers have valid credentials configured.
    
    Returns dict of provider -> status info
    """
    status = {}
    
    # Tradier
    tradier_key = os.environ.get("TRADIER_API_KEY")
    tradier_sandbox = os.environ.get("TRADIER_SANDBOX", "true").lower() == "true"
    status["tradier"] = {
        "has_credentials": bool(tradier_key),
        "mode": "sandbox" if tradier_sandbox else "PRODUCTION",
        "env_var": "TRADIER_API_KEY",
    }
    
    # Public.com
    public_token = os.environ.get("PUBLIC_ACCESS_TOKEN")
    status["public"] = {
        "has_credentials": bool(public_token),
        "mode": "api",
        "env_var": "PUBLIC_ACCESS_TOKEN",
    }
    
    # Yahoo (no credentials needed)
    status["yahoo"] = {
        "has_credentials": True,
        "mode": "public",
        "env_var": None,
    }
    
    # Mock (always available)
    status["mock"] = {
        "has_credentials": True,
        "mode": "simulated",
        "env_var": None,
    }
    
    # CSV
    csv_path = os.environ.get("MARKET_DATA_CSV_PATH")
    status["csv"] = {
        "has_credentials": bool(csv_path),
        "mode": "file",
        "env_var": "MARKET_DATA_CSV_PATH",
    }
    
    return status


def parse_args():
    """Parse command line arguments."""
    parser = argparse.ArgumentParser(
        description="VOLARIS Daily Runner - End-to-end options analysis pipeline",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Environment Variables:
  MARKET_DATA_PROVIDER    Provider(s): mock|csv|tradier|yahoo|public
                          Combinations: yahoo+tradier, yahoo+tradier+public
  TRADIER_API_KEY         API key for Tradier (required if using tradier)
  TRADIER_SANDBOX         true|false - use sandbox environment (default: true)
  PUBLIC_ACCESS_TOKEN     Bearer token for Public.com (required if using public)
  VOLARIS_UNIVERSE        Comma-separated symbols (default: SPY,QQQ,IWM)
  VOLARIS_TOP_N           Number of recommendations (default: 3)
  VOLARIS_ACCOUNT_EQUITY  Account equity (default: 75000)
  VOLARIS_PORTFOLIO_FILE  Path to open positions JSON
  VOLARIS_OUTPUT_DIR      Output directory (default: outputs)

Examples:
  python -m volaris.run.cli
  python -m volaris.run.cli --symbols SPY,QQQ --equity 100000
  python -m volaris.run.cli --dry-run
  
  # With real data providers:
  MARKET_DATA_PROVIDER=yahoo python -m volaris.run.cli
  MARKET_DATA_PROVIDER=yahoo+tradier python -m volaris.run.cli

Safety:
  Mock data is NEVER used unless explicitly allowed via --allow-mock.
  If all configured providers fail, the run will abort.
        """
    )
    
    parser.add_argument(
        "--symbols",
        type=str,
        help="Comma-separated list of symbols to analyze (overrides VOLARIS_UNIVERSE)",
    )
    
    parser.add_argument(
        "--equity",
        type=float,
        help="Account equity for sizing (overrides VOLARIS_ACCOUNT_EQUITY)",
    )
    
    parser.add_argument(
        "--output-dir",
        type=str,
        help="Output directory (overrides VOLARIS_OUTPUT_DIR)",
    )
    
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Run full pipeline but suppress file exports (still pulls real data)",
    )
    
    parser.add_argument(
        "--top-n",
        type=int,
        help="Number of top recommendations (overrides VOLARIS_TOP_N)",
    )
    
    parser.add_argument(
        "--allow-mock",
        action="store_true",
        help="Allow mock data provider (REQUIRED if using mock, prevents silent fallback)",
    )
    
    parser.add_argument(
        "--verbose",
        "-v",
        action="store_true",
        help="Enable verbose output with provider diagnostics",
    )
    
    return parser.parse_args()


def main():
    """Main entry point."""
    args = parse_args()
    run_timestamp = datetime.now()
    
    # =========================================================================
    # STEP 1: Verify dotenv loaded
    # =========================================================================
    if not _DOTENV_LOADED:
        print("=" * 70)
        print("WARNING: python-dotenv not installed")
        print("=" * 70)
        print("Environment variables from .env file will NOT be loaded.")
        print("Install with: pip install python-dotenv")
        print()
        print("Continuing with system environment variables only...")
        print()
    
    # =========================================================================
    # STEP 2: Validate provider configuration
    # =========================================================================
    provider_str = os.environ.get("MARKET_DATA_PROVIDER", "mock").lower()
    providers, provider_warnings, provider_errors = _validate_provider_string(provider_str)
    
    if provider_errors:
        print("=" * 70)
        print("PROVIDER CONFIGURATION ERROR")
        print("=" * 70)
        for err in provider_errors:
            print(f"  ERROR: {err}")
        print()
        print("Set MARKET_DATA_PROVIDER to a valid provider or combination.")
        sys.exit(1)
    
    if not providers:
        providers = ["mock"]
        print("WARNING: No providers configured, defaulting to mock")
    
    # =========================================================================
    # STEP 3: Check credentials for requested providers
    # =========================================================================
    cred_status = _check_provider_credentials()
    
    enabled_providers = []
    disabled_providers = []
    
    for prov in providers:
        if cred_status[prov]["has_credentials"]:
            enabled_providers.append(prov)
        else:
            disabled_providers.append(prov)
    
    # =========================================================================
    # STEP 4: Mock data guardrails
    # =========================================================================
    uses_mock = "mock" in enabled_providers
    all_real_disabled = all(p not in enabled_providers for p in REAL_PROVIDERS if p in providers)
    
    # If mock is requested (explicitly or as only working provider)
    if uses_mock and not args.allow_mock:
        _print_banner("MOCK DATA DETECTED - RUN BLOCKED")
        print()
        print("Mock provider produces SIMULATED data unsuitable for trading decisions.")
        print()
        print("To proceed with mock data (testing only):")
        print("  python -m volaris.run.cli --allow-mock")
        print()
        print("To use real data, configure a provider:")
        print("  export MARKET_DATA_PROVIDER=yahoo")
        print("  export MARKET_DATA_PROVIDER=tradier")
        print("  export TRADIER_API_KEY=<your_key>")
        print()
        sys.exit(1)
    
    # If all real providers failed and mock not allowed
    if all_real_disabled and not uses_mock and not args.allow_mock:
        _print_banner("ALL PROVIDERS UNAVAILABLE - RUN BLOCKED")
        print()
        print("Configured providers: " + ", ".join(providers))
        print("Available providers:  " + ", ".join(enabled_providers) if enabled_providers else "NONE")
        print()
        print("Missing credentials:")
        for prov in disabled_providers:
            env_var = cred_status[prov]["env_var"]
            print(f"  {prov}: set {env_var}")
        print()
        print("To proceed with mock data (testing only):")
        print("  python -m volaris.run.cli --allow-mock")
        print()
        sys.exit(1)
    
    # =========================================================================
    # STEP 5: Print provider summary
    # =========================================================================
    print("=" * 70)
    print(f"VOLARIS CLI - {run_timestamp.strftime('%Y-%m-%d %H:%M:%S')}")
    print("=" * 70)
    
    print("\nPROVIDER STATUS:")
    for prov in providers:
        status = cred_status[prov]
        if status["has_credentials"]:
            mode = status["mode"]
            print(f"  [ENABLED]  {prov.upper()} ({mode})")
        else:
            env_var = status["env_var"]
            print(f"  [DISABLED] {prov.upper()} - missing {env_var}")
    
    if provider_warnings:
        print()
        for warn in provider_warnings:
            print(f"  WARNING: {warn}")
    
    if uses_mock:
        print()
        _print_banner("MOCK DATA IN USE - NOT FOR TRADING")
    
    print()
    
    # =========================================================================
    # STEP 6: Parse CLI arguments
    # =========================================================================
    symbols = None
    if args.symbols:
        symbols = [s.strip().upper() for s in args.symbols.split(",") if s.strip()]
    
    if args.top_n:
        os.environ["VOLARIS_TOP_N"] = str(args.top_n)
    
    # =========================================================================
    # STEP 7: Load configuration
    # =========================================================================
    config = load_config(
        symbols=symbols,
        equity=args.equity,
        output_dir=args.output_dir,
        dry_run=args.dry_run,
    )
    
    # Display configuration
    print("CONFIGURATION:")
    print(f"  Symbols:      {', '.join(config.symbols)}")
    print(f"  Equity:       ${config.account_equity:,.2f}")
    print(f"  Top N:        {config.top_n}")
    print(f"  Output Dir:   {config.output_dir}")
    print(f"  Dry Run:      {config.dry_run}")
    print()
    
    if args.dry_run:
        print("-" * 70)
        print("DRY RUN MODE: Pipeline will execute fully but NO files will be written.")
        print("-" * 70)
        print()
    
    # =========================================================================
    # STEP 8: Run the pipeline
    # =========================================================================
    try:
        result = run_volaris_day(config)
        
        # =====================================================================
        # STEP 9: Post-run summary with confidence visibility
        # =====================================================================
        print()
        print("=" * 70)
        print("RUN SUMMARY")
        print("=" * 70)
        print(f"  Timestamp:       {run_timestamp.strftime('%Y-%m-%d %H:%M:%S')}")
        print(f"  Symbols:         {', '.join(result.symbols_processed)}")
        print(f"  Providers Used:  {', '.join(enabled_providers)}")
        print(f"  Candidates:      {result.total_candidates}")
        print(f"  Recommendations: {result.recommendations.approved_count if result.recommendations else 0}")
        print(f"  Tickets:         {len(result.tickets)}")
        print(f"  Files Exported:  {len(result.files_exported)}")
        
        if result.errors:
            print()
            print(f"  ERRORS: {len(result.errors)}")
            for err in result.errors[:5]:
                print(f"    - {err}")
        
        # Check for NO-TRADE conditions
        if result.recommendations and result.recommendations.approved_count == 0:
            print()
            _print_banner("NO TRADES RECOMMENDED TODAY", char="*")
            print()
            if result.recommendations.rejected_summary:
                print(f"Rejection reasons: {result.recommendations.rejected_summary}")
            print()
        
        # Exit code based on errors
        if result.errors:
            sys.exit(1)
        sys.exit(0)
        
    except KeyboardInterrupt:
        print("\n")
        print("=" * 70)
        print("RUN CANCELLED BY USER")
        print("=" * 70)
        sys.exit(130)
    except Exception as e:
        print("\n")
        _print_banner("FATAL ERROR")
        print()
        print(f"Error: {e}")
        print()
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
