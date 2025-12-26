"""
Safe Runner Wrapper

Subprocess wrapper for executing VOLARIS CLI from the UI.
This is recommendation-only - no broker execution.
"""

import subprocess
import sys
import os
from dataclasses import dataclass
from typing import Optional, Tuple
from datetime import datetime


@dataclass
class RunResult:
    """Result of a VOLARIS CLI run."""
    
    success: bool = False
    exit_code: int = -1
    stdout: str = ""
    stderr: str = ""
    duration_seconds: float = 0.0
    timestamp: datetime = None
    
    def __post_init__(self):
        if self.timestamp is None:
            self.timestamp = datetime.now()


def run_volaris_cli(
    dry_run: bool = False,
    symbols: Optional[str] = None,
    timeout_seconds: int = 300,
) -> RunResult:
    """
    Execute VOLARIS CLI in a subprocess.
    
    SECURITY NOTES:
    - Does NOT pass any secrets - relies on environment already set
    - Does NOT execute trades - CLI is recommendation-only
    - Captures stdout/stderr for display
    - Has timeout to prevent hanging
    
    Args:
        dry_run: If True, passes --dry-run flag
        symbols: Optional comma-separated symbols to analyze
        timeout_seconds: Max time to wait for completion
    
    Returns:
        RunResult with success status and output
    """
    result = RunResult()
    start_time = datetime.now()
    
    # Build command
    cmd = [sys.executable, "-m", "volaris.run.cli"]
    
    if dry_run:
        cmd.append("--dry-run")
    
    if symbols:
        cmd.extend(["--symbols", symbols])
    
    try:
        # Execute subprocess
        process = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            cwd=_get_project_root(),
            env=os.environ.copy(),  # Pass current environment
        )
        
        result.exit_code = process.returncode
        result.stdout = process.stdout
        result.stderr = process.stderr
        result.success = process.returncode == 0
        
    except subprocess.TimeoutExpired:
        result.success = False
        result.exit_code = -1
        result.stderr = f"Run timed out after {timeout_seconds} seconds"
    
    except Exception as e:
        result.success = False
        result.exit_code = -1
        result.stderr = f"Failed to execute: {str(e)}"
    
    result.duration_seconds = (datetime.now() - start_time).total_seconds()
    result.timestamp = start_time
    
    return result


def _get_project_root() -> str:
    """Get the VOLARIS project root directory."""
    # This file is at volaris/ui/runner.py
    # Project root is 2 levels up
    current = os.path.dirname(os.path.abspath(__file__))
    return os.path.dirname(os.path.dirname(current))


def check_cli_available() -> Tuple[bool, str]:
    """
    Check if VOLARIS CLI is available.
    
    Returns:
        (available, message)
    """
    try:
        process = subprocess.run(
            [sys.executable, "-m", "volaris.run.cli", "--help"],
            capture_output=True,
            text=True,
            timeout=10,
            cwd=_get_project_root(),
        )
        
        if process.returncode == 0:
            return True, "CLI available"
        else:
            return False, f"CLI returned error: {process.stderr[:200]}"
    
    except subprocess.TimeoutExpired:
        return False, "CLI check timed out"
    
    except Exception as e:
        return False, f"CLI not available: {str(e)}"
