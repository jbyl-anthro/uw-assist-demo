#!/usr/bin/env python3
"""
UW Assist - Demo Workflow Runner
================================

Demonstrates the complete underwriting workflow with a sample submission.

Usage:
    python demo_workflow.py [--submission path/to/submission.json] [--verbose]
"""

import argparse
import asyncio
import json
import sys
from datetime import datetime
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent))

from agents.orchestrator import OrchestratorAgent
from agents.base import WorkflowStatus
from mcp.mock_servers import MockMCPConnections
from audit.exporter import RegulatoryExporter


def print_header(text: str, char: str = "=") -> None:
    """Print a formatted header."""
    print(f"\n{char * 60}")
    print(f"  {text}")
    print(f"{char * 60}\n")


def print_audit_entry(entry, verbose: bool = False) -> None:
    """Print a formatted audit entry."""
    confidence_pct = entry.confidence_score * 100

    # Color coding based on confidence
    if confidence_pct >= 90:
        status = "[HIGH]"
    elif confidence_pct >= 75:
        status = "[MED] "
    else:
        status = "[LOW] "

    review_flag = " [REVIEW REQUIRED]" if entry.human_review_required else ""

    print(f"\n  {status} {entry.action}{review_flag}")
    print(f"        Agent: {entry.agent_id}")
    print(f"        Time: {entry.timestamp}")
    print(f"        Confidence: {confidence_pct:.0f}%")

    if entry.sop_reference:
        print(f"        SOP: {entry.sop_reference}")

    if verbose:
        print(f"        Rationale: {entry.decision_rationale[:200]}...")


def print_workflow_summary(workflow) -> None:
    """Print workflow summary."""
    print_header("WORKFLOW SUMMARY")

    extracted = workflow.extracted_data
    named_insured = extracted.get("named_insured", {})
    wc = extracted.get("workers_compensation", {})

    print(f"  Submission ID:    {workflow.submission_id}")
    print(f"  Status:           {workflow.status.value}")
    print(f"  Insured:          {named_insured.get('legal_name', 'Unknown')}")
    print(f"  FEIN:             {named_insured.get('fein', 'Unknown')}")
    print(f"  States:           {', '.join(extracted.get('states', []))}")
    print(f"  Total Payroll:    ${wc.get('total_payroll', 0):,.0f}")
    print(f"  Experience Mod:   {wc.get('experience_mod', {}).get('mod_factor', 1.0) if isinstance(wc.get('experience_mod'), dict) else 1.0}")

    print(f"\n  Audit Entries:    {len(workflow.audit_log)}")
    print(f"  Human Reviews:    {len([e for e in workflow.audit_log if e.human_review_required])}")
    print(f"  Checkpoints:      {len(workflow.human_checkpoints)}")

    if workflow.premium_data:
        print(f"\n  Manual Premium:   ${workflow.premium_data.get('manual_premium', 0):,.2f}")
        print(f"  Final Premium:    ${workflow.premium_data.get('final_premium', 0):,.2f}")


def print_compliance_results(workflow) -> None:
    """Print compliance check results."""
    print_header("COMPLIANCE VALIDATION", "-")

    for check in workflow.compliance_checks:
        status = "[PASS]" if check.get("passed") else "[FAIL]"
        print(f"  {status} {check.get('check_name', 'Unknown')}")
        if not check.get("passed"):
            print(f"        Details: {check.get('details', '')[:100]}")
            if check.get("remediation"):
                print(f"        Remediation: {check.get('remediation')}")


def print_forms_selected(workflow) -> None:
    """Print selected forms."""
    print_header("FORMS SELECTED", "-")

    for form in workflow.forms_selected:
        print(f"  {form.get('form_number', 'Unknown')} - {form.get('name', 'Unknown')[:50]}")
        if form.get("reason"):
            print(f"        Reason: {form.get('reason')}")


async def run_demo(submission_path: str, verbose: bool = False) -> None:
    """Run the complete demo workflow."""
    print_header("UW ASSIST - UNDERWRITING OPERATIONS DEMO")
    print(f"  Started: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"  Submission: {submission_path}")

    # Load submission data
    print("\n  Loading submission data...")
    with open(submission_path) as f:
        submission_data = json.load(f)

    # Load loss runs
    loss_runs_path = Path(submission_path).parent / "loss_runs.json"
    if loss_runs_path.exists():
        print(f"  Loading loss runs from {loss_runs_path}...")
        with open(loss_runs_path) as f:
            submission_data["loss_runs"] = json.load(f)

    # Initialize MCP connections
    print("  Initializing MCP connections...")
    mcp = MockMCPConnections(data_path=Path(submission_path).parent)

    # Initialize orchestrator
    print("  Initializing orchestrator agent...")
    orchestrator = OrchestratorAgent(mcp_connections=mcp)

    # Process submission
    print_header("PROCESSING SUBMISSION")

    submission_id = submission_data.get("submission_id", "SUB-DEMO-001")
    print(f"  Processing {submission_id}...")

    workflow = await orchestrator.process_new_submission(
        submission_id=submission_id,
        raw_input=submission_data
    )

    # Print audit trail
    print_header("AUDIT TRAIL")
    for entry in workflow.audit_log:
        print_audit_entry(entry, verbose)

    # Print results
    print_workflow_summary(workflow)
    print_compliance_results(workflow)
    print_forms_selected(workflow)

    # Check for human review requirements
    if workflow.requires_human_review():
        print_header("HUMAN REVIEW REQUIRED", "!")
        print("  The following items require human review:\n")
        for entry in workflow.audit_log:
            if entry.human_review_required and entry.human_decision is None:
                print(f"  - {entry.action}")
                print(f"    Rationale: {entry.decision_rationale[:150]}...")
                print()

    # Export audit trail
    print_header("AUDIT EXPORT")
    exporter = RegulatoryExporter(output_dir=Path("./audit_exports"))

    # Export in NAIC format
    naic_path = exporter.save_export(workflow, format_type="naic")
    print(f"  NAIC Format:     {naic_path}")

    # Export in Colorado format
    colorado_path = exporter.save_export(workflow, format_type="colorado")
    print(f"  Colorado Format: {colorado_path}")

    print_header("DEMO COMPLETE")
    print(f"  Final Status: {workflow.status.value}")
    print(f"  Total Processing Time: {len(workflow.audit_log)} agent decisions")
    print(f"  Audit Trail: {len(workflow.audit_log)} entries logged")

    return workflow


def main():
    parser = argparse.ArgumentParser(
        description="UW Assist - Demo Workflow Runner",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
    python demo_workflow.py
    python demo_workflow.py --submission data/sample_submission.json
    python demo_workflow.py --verbose
        """
    )

    parser.add_argument(
        "--submission",
        type=str,
        default="data/sample_submission.json",
        help="Path to submission JSON file"
    )

    parser.add_argument(
        "--verbose", "-v",
        action="store_true",
        help="Show detailed output including full rationales"
    )

    args = parser.parse_args()

    # Resolve submission path
    submission_path = Path(args.submission)
    if not submission_path.is_absolute():
        submission_path = Path(__file__).parent / submission_path

    if not submission_path.exists():
        print(f"Error: Submission file not found: {submission_path}")
        sys.exit(1)

    # Run the demo
    try:
        asyncio.run(run_demo(str(submission_path), args.verbose))
    except KeyboardInterrupt:
        print("\n\nDemo interrupted by user.")
        sys.exit(0)
    except Exception as e:
        print(f"\nError: {e}")
        if args.verbose:
            import traceback
            traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
