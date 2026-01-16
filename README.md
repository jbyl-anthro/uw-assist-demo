# UW Assist - Commercial Casualty Underwriting Operations Demo

A demonstration of Claude-powered agents transforming underwriting operations for P&C carrier executives.

## Overview

This system demonstrates how AI agents can automate 60%+ of the administrative work in commercial casualty underwriting while maintaining full regulatory compliance and human oversight.

**Key Capabilities:**
- Automated submission intake and data extraction
- Loss history analysis and risk assessment
- Rating with Duck Creek field population
- Intelligent form and endorsement selection
- NAIC Model Bulletin compliant audit trails
- Human-in-the-loop checkpoints for risk decisions

## Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                    ORCHESTRATOR AGENT                           │
│  - Routes work to appropriate subagents                        │
│  - Maintains workflow state                                     │
│  - Enforces human-in-the-loop checkpoints                      │
│  - Generates audit trail                                        │
└─────────────────────────────────────────────────────────────────┘
                              │
        ┌─────────────────────┼─────────────────────┐
        │                     │                     │
        ▼                     ▼                     ▼
┌───────────────┐   ┌───────────────┐   ┌───────────────┐
│ INTAKE AGENT  │   │ RATING AGENT  │   │ COMPLIANCE    │
│               │   │               │   │ AGENT         │
│ - Parse broker│   │ - Field       │   │               │
│   submissions │   │   population  │   │ - Form        │
│ - Extract     │   │ - Premium     │   │   selection   │
│   structured  │   │   calculation │   │   validation  │
│   data        │   │ - Issuing     │   │ - Regulatory  │
│ - Classify    │   │   company     │   │   checks      │
│   risk type   │   │   selection   │   │ - Audit       │
└───────────────┘   └───────────────┘   │   logging     │
                                        └───────────────┘
```

## Quick Start

### Prerequisites
- Python 3.10+
- No external API keys required (demo mode uses mock responses)

### Installation

```bash
cd ~/uw-demo

# (Optional) Create virtual environment
python3 -m venv venv
source venv/bin/activate

# Install dependencies
pip install -r requirements.txt
```

### Run the Demo

```bash
# Run the full workflow demo
python demo_workflow.py

# Run with verbose output
python demo_workflow.py --verbose

# Use a custom submission
python demo_workflow.py --submission path/to/submission.json
```

### Export Audit Trail

```bash
# Export in NAIC Model Bulletin format
python export_audit.py --format naic

# Export in Colorado AI Act format
python export_audit.py --format colorado

# List available formats
python export_audit.py --list-formats
```

### Run Live Interactive Demo (Recommended for Executives)

```bash
# Start the demo server
python3 server.py

# Open in browser
open http://localhost:8000
```

This runs a live demo with:
- Real-time streaming of agent decisions
- Animated audit trail as workflow progresses
- Interactive human review approval dialogs
- Live compliance check updates
- Downloadable audit trail export

### View Static Dashboard

```bash
# Start local server
python -m http.server 8080 --directory ui/

# Open in browser
open http://localhost:8080/index.html
```

## Project Structure

```
uw-demo/
├── agents/                    # Agent implementations
│   ├── __init__.py
│   ├── base.py               # Base classes and types
│   ├── orchestrator.py       # Main workflow coordinator
│   ├── intake.py             # Document extraction
│   ├── rating.py             # Premium calculation
│   └── compliance.py         # Regulatory validation
├── audit/                     # Audit trail exports
│   ├── __init__.py
│   └── exporter.py           # Regulatory format exports
├── data/                      # Sample data
│   ├── sample_submission.json
│   ├── loss_runs.json
│   └── sops/
│       └── sop_wc_001.json
├── mcp/                       # MCP server mocks
│   ├── __init__.py
│   └── mock_servers.py
├── ui/                        # Web dashboard
│   └── index.html
├── demo_workflow.py           # Main demo script
├── export_audit.py            # Audit export utility
├── requirements.txt
└── README.md
```

## Sample Output

```
============================================================
  WORKFLOW SUMMARY
============================================================

  Submission ID:    SUB-2026-001
  Status:           blocked_human_required
  Insured:          Crystal Clean Environmental Services, LLC
  FEIN:             12-3456789
  States:           IL, IN, OH, MI, WI
  Total Payroll:    $22,650,000
  Experience Mod:   1.24

  Audit Entries:    10
  Human Reviews:    2
  Checkpoints:      2

  Manual Premium:   $1,655,545.80
  Final Premium:    $1,990,487.61
```

## Key Demo Talking Points

### 1. "We Don't Replace Underwriters - We Multiply Them"

The demo shows agents handling routine processing while flagging items that require human judgment (like the high experience mod case). This is the "1 UW becomes 5" value proposition.

### 2. "Full Regulatory Auditability from Day One"

Every AI decision is logged with:
- What data was used
- Why the decision was made
- Confidence level
- Human oversight checkpoints

### 3. "We Integrate With Your Existing Systems"

MCP connections to Duck Creek, document stores, compliance systems - not a rip-and-replace.

### 4. "This Isn't a POC - This Is Production Architecture"

- Orchestrator + subagent architecture (scalable)
- Immutable audit logs (regulatory compliant)
- Human-in-the-loop checkpoints (safe)
- SOP-driven decisions (consistent)

## Regulatory Compliance

### NAIC Model Bulletin (2023)
- All AI decisions documented with rationale
- Human oversight points clearly marked
- Data inputs used are tracked
- Confidence scores provided

### Colorado AI Act
- Bias testing documentation included
- Consumer disclosure provisions
- Board-approved governance policy
- Consumer rights (explanation, appeal) documented

### State Filing Requirements
- Validates issuing company licensing
- Ensures filed rates used
- Form selection per state mandates

## Customization

### Adding New States

Edit `agents/rating.py` to add state-specific forms:

```python
FORMS_LIBRARY["state_mandatory"]["NY"] = [
    {"form_number": "WC 31 03 01", ...}
]
```

### Adjusting Review Thresholds

Edit `data/sops/sop_wc_001.json`:

```json
"mod_thresholds": {
    "auto_approve_max": 1.15,
    "senior_review_min": 1.25,
    "decline_threshold": 1.75
}
```

### Connecting to Real APIs

Replace mock MCP servers in `mcp/mock_servers.py` with actual integrations.

## License

Demo code for evaluation purposes.

---

Built with Claude (Anthropic) | NAIC Model Bulletin Compliant
