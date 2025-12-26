# VOLARIS Professional Desk UI

A read-only dashboard for visualizing VOLARIS outputs. This UI is a **glass cockpit** — it displays data but does not modify trading logic or execute trades.

## Quick Start

```bash
# Install Streamlit if not already installed
pip install streamlit matplotlib

# Run the UI
streamlit run volaris/ui/app.py
```

The UI will open at `http://localhost:8501`.

## Pages

### 1. Today (Dashboard)
- **Run summary**: Date, providers, symbols analyzed
- **Market regime**: Volatility, trend, event risk, confidence
- **Data confidence**: Level, score, provider status, warnings
- **Top trades**: Table with score, strategy, max loss/profit
- **Ticket preview**: Selected ticket details
- **Run VOLARIS**: Execute CLI with confirmation

### 2. Trade Tickets
- List all tickets for selected run date
- Full ticket view with legs, pricing, risk, management plan
- Copy ticket text for manual use

### 3. Portfolio & Risk
- Open positions summary
- Aggregation by strategy and underlying
- Greeks summary (delta, theta, vega)
- Concentration warnings

### 4. Management
- Management decisions grouped by urgency
- **FORCE_EXIT** visually prominent
- CUT_LOSS, TAKE_PROFIT, ROLL, HOLD sections

### 5. History
- Trends over time (candidates, approved, confidence)
- Matplotlib charts
- Historical run table

## Data Sources (Read-Only)

The UI reads these output files from `outputs/`:

| File | Content |
|------|---------|
| `YYYY-MM-DD_recommendations.json` | Run results, recommendations |
| `YYYY-MM-DD_tickets.txt` | Formatted trade tickets |
| `YYYY-MM-DD_tickets.csv` | Tickets in CSV format |
| `YYYY-MM-DD_management.json` | Management decisions |

Portfolio data from `data/open_positions.json`.

## Security Notes

### What This UI Does NOT Do
- ❌ Execute trades or connect to brokers
- ❌ Modify trading logic or strategy parameters
- ❌ Expose API keys or environment variables
- ❌ Change VOLARIS engine behavior

### What This UI Does
- ✅ Display read-only VOLARIS outputs
- ✅ Optionally run CLI (recommendation-only)
- ✅ Show data confidence and warnings
- ✅ Provide export file links

### Run VOLARIS Button
The "Run VOLARIS Now" button:
1. Requires explicit confirmation checkbox
2. Executes CLI via subprocess
3. Uses environment variables already set (never prompts for secrets)
4. Is recommendation-only — no broker execution
5. Captures and displays stdout/stderr

## Configuration

UI settings (display only, no trading logic):

| Setting | Default | Description |
|---------|---------|-------------|
| `outputs_dir` | `outputs` | Directory for VOLARIS output files |
| `data_dir` | `data` | Directory for data files |
| `auto_refresh` | `False` | Auto-refresh disabled by default |

## File Structure

```
volaris/ui/
├── __init__.py      # Package exports
├── app.py           # Streamlit entry point
├── models.py        # Display-only dataclasses
├── loader.py        # Safe file parsing
├── render.py        # Reusable UI components
├── charts.py        # Matplotlib history charts
└── runner.py        # Safe subprocess wrapper
```

## Requirements

```
streamlit>=1.28.0
matplotlib>=3.7.0
```

## Example Screenshots

*(Placeholder for screenshots)*

### Today Dashboard
```
┌─────────────────────────────────────────────────────────────────┐
│ 📊 VOLARIS - Today                                              │
├─────────────────────────────────────────────────────────────────┤
│ Run Date: 2025-12-26  │  Providers: yahoo+tradier+public        │
├──────────────────────────┬──────────────────────────────────────┤
│ REGIME                   │ DATA CONFIDENCE                      │
│ Vol: NORMAL_IV           │ Level: HIGH                          │
│ Trend: RANGE_BOUND       │ Score: 0.87                          │
│ Event: NORMAL            │ Providers: 3/3 active                │
└──────────────────────────┴──────────────────────────────────────┘
```

### NO-TRADE Day
```
┌─────────────────────────────────────────────────────────────────┐
│ ⛔ NO TRADES RECOMMENDED TODAY                                  │
│                                                                 │
│ The analysis completed but no trades met approval criteria.    │
│ Rejection reasons: delta_out_of_range: 5, insufficient_premium │
└─────────────────────────────────────────────────────────────────┘
```

### Management - FORCE_EXIT
```
┌─────────────────────────────────────────────────────────────────┐
│ 🔴 FORCE EXIT (1)                                               │
├─────────────────────────────────────────────────────────────────┤
│ IC_SPY_20250110 — IMMEDIATE ACTION REQUIRED                     │
│ Reason: Breached stop loss, down 80%                           │
│ P&L: -75% | Days Held: 15                                      │
└─────────────────────────────────────────────────────────────────┘
```

## Troubleshooting

### "No VOLARIS Runs Found"
Generate data by running:
```bash
python -m volaris.run.cli
```

### Charts Not Displaying
Ensure matplotlib is installed:
```bash
pip install matplotlib
```

### CLI Not Available
Check that VOLARIS is properly installed and the CLI works:
```bash
python -m volaris.run.cli --help
```

## Development

Run tests:
```bash
pytest tests/test_ui_loader.py -v
```

Run with auto-reload:
```bash
streamlit run volaris/ui/app.py --server.runOnSave=true
```
