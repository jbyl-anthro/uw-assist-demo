#!/usr/bin/env python3
"""
UW Assist - Audit Trail Export Utility
======================================

Export audit trails in various regulatory formats.

Usage:
    python export_audit.py --format naic --submission-id SUB-2026-001
    python export_audit.py --format colorado --submission-id SUB-2026-001
    python export_audit.py --list-formats
"""

import argparse
import asyncio
import json
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from agents.orchestrator import OrchestratorAgent
from agents.base import SubmissionWorkflow, WorkflowStatus
from mcp.mock_servers import MockMCPConnections
from audit.exporter import RegulatoryExporter


SUPPORTED_FORMATS = {
    "naic": "NAIC Model Bulletin (2023)",
    "colorado": "Colorado SB21-169 / Colorado AI Act",
    "nydfs": "New York DFS Circular Letter"
}


def list_formats():
    """List supported export formats."""
    print("\nSupported Export Formats:")
    print("-" * 40)
    for fmt, desc in SUPPORTED_FORMATS.items():
        print(f"  {fmt:12} - {desc}")
    print()


async def run_and_export(submission_id: str, format_type: str, output_dir: str) -> Path:
    """Run workflow and export audit trail."""
    # Load submission data
    data_dir = Path(__file__).parent / "data"
    submission_path = data_dir / "sample_submission.json"

    if not submission_path.exists():
        raise FileNotFoundError(f"Sample submission not found: {submission_path}")

    with open(submission_path) as f:
        submission_data = json.load(f)

    # Load loss runs
    loss_runs_path = data_dir / "loss_runs.json"
    if loss_runs_path.exists():
        with open(loss_runs_path) as f:
            submission_data["loss_runs"] = json.load(f)

    # Override submission ID if provided
    if submission_id:
        submission_data["submission_id"] = submission_id
    else:
        submission_id = submission_data.get("submission_id", "SUB-DEMO-001")

    # Initialize and run workflow
    print(f"Processing submission {submission_id}...")
    mcp = MockMCPConnections(data_path=data_dir)
    orchestrator = OrchestratorAgent(mcp_connections=mcp)

    workflow = await orchestrator.process_new_submission(
        submission_id=submission_id,
        raw_input=submission_data
    )

    # Export audit trail
    print(f"Exporting audit trail in {format_type} format...")
    exporter = RegulatoryExporter(output_dir=Path(output_dir))

    output_path = exporter.save_export(workflow, format_type=format_type)

    return output_path


def main():
    parser = argparse.ArgumentParser(
        description="UW Assist - Audit Trail Export Utility",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
    python export_audit.py --format naic
    python export_audit.py --format colorado --submission-id SUB-2026-001
    python export_audit.py --list-formats
    python export_audit.py --format naic --output-dir ./exports
        """
    )

    parser.add_argument(
        "--format", "-f",
        type=str,
        choices=list(SUPPORTED_FORMATS.keys()),
        default="naic",
        help="Export format (default: naic)"
    )

    parser.add_argument(
        "--submission-id", "-s",
        type=str,
        help="Submission ID to export (uses sample if not specified)"
    )

    parser.add_argument(
        "--output-dir", "-o",
        type=str,
        default="./audit_exports",
        help="Output directory for export files"
    )

    parser.add_argument(
        "--list-formats",
        action="store_true",
        help="List supported export formats and exit"
    )

    args = parser.parse_args()

    if args.list_formats:
        list_formats()
        sys.exit(0)

    print(f"\nUW Assist - Audit Trail Export")
    print(f"{'=' * 40}")
    print(f"Format:        {args.format} ({SUPPORTED_FORMATS[args.format]})")
    print(f"Submission:    {args.submission_id or 'Sample submission'}")
    print(f"Output Dir:    {args.output_dir}")
    print()

    try:
        output_path = asyncio.run(run_and_export(
            submission_id=args.submission_id,
            format_type=args.format,
            output_dir=args.output_dir
        ))

        print(f"\nExport complete!")
        print(f"Output file: {output_path}")
        print()

        # Show preview
        print("Preview (first 50 lines):")
        print("-" * 40)
        with open(output_path) as f:
            lines = f.readlines()[:50]
            print("".join(lines))
        if len(lines) == 50:
            print("... (truncated)")
        print()

    except Exception as e:
        print(f"Error: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
