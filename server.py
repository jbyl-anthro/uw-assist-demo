#!/usr/bin/env python3
"""
UW Assist - Live Demo Web Server
================================

FastAPI server that runs the underwriting workflow with real-time
streaming updates for executive demonstrations.

Usage:
    python server.py
    # Then open http://localhost:8000
"""

import asyncio
import json
import uuid
from datetime import datetime
from pathlib import Path
from typing import Dict, Any, Optional, List
from collections import deque

from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse, StreamingResponse, FileResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

import sys
sys.path.insert(0, str(Path(__file__).parent))

from agents.orchestrator import OrchestratorAgent
from agents.base import SubmissionWorkflow, WorkflowStatus, AuditLogEntry, HumanCheckpoint
from mcp.mock_servers import MockMCPConnections
from audit.exporter import RegulatoryExporter

app = FastAPI(
    title="UW Assist - Underwriting Operations Demo",
    description="AI-powered commercial casualty underwriting workflow demonstration",
    version="1.0.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Global state
demo_state: Dict[str, Any] = {
    "workflows": {},
    "current_workflow_id": None,
    "orchestrator": None,
    "mcp": None,
    "event_queue": None,
    "processing": False
}


def init_demo():
    """Initialize the demo environment."""
    data_path = Path(__file__).parent / "data"
    demo_state["mcp"] = MockMCPConnections(data_path=data_path)
    demo_state["orchestrator"] = OrchestratorAgent(mcp_connections=demo_state["mcp"])
    demo_state["event_queue"] = asyncio.Queue()


def load_sample_submission() -> Dict[str, Any]:
    """Load the sample submission data."""
    data_path = Path(__file__).parent / "data"

    with open(data_path / "sample_submission.json") as f:
        submission = json.load(f)

    with open(data_path / "loss_runs.json") as f:
        submission["loss_runs"] = json.load(f)

    return submission


class ApprovalRequest(BaseModel):
    checkpoint_id: str
    decision: str
    reviewer: str = "Sarah Chen"
    notes: Optional[str] = None


@app.on_event("startup")
async def startup_event():
    """Initialize on server startup."""
    init_demo()


@app.get("/", response_class=HTMLResponse)
async def root():
    """Serve the main demo page."""
    return FileResponse(Path(__file__).parent / "ui" / "demo.html")


@app.get("/api/health")
async def health_check():
    """Health check endpoint."""
    return {"status": "healthy", "timestamp": datetime.utcnow().isoformat()}


@app.post("/api/workflow/start")
async def start_workflow():
    """Start a new workflow processing."""
    if demo_state["processing"]:
        raise HTTPException(status_code=400, detail="Workflow already in progress")

    submission = load_sample_submission()
    workflow_id = submission.get("submission_id", f"SUB-{uuid.uuid4().hex[:8].upper()}")

    demo_state["current_workflow_id"] = workflow_id
    demo_state["event_queue"] = asyncio.Queue()
    demo_state["processing"] = True

    # Start processing in background
    asyncio.create_task(process_workflow_background(workflow_id, submission))

    return {
        "workflow_id": workflow_id,
        "status": "started",
        "message": "Workflow started. Connect to /api/workflow/stream for real-time updates."
    }


@app.get("/api/workflow/stream")
async def stream_workflow():
    """Stream workflow progress using Server-Sent Events."""

    async def event_generator():
        queue = demo_state["event_queue"]
        if not queue:
            yield f"data: {json.dumps({'type': 'error', 'message': 'No workflow started'})}\n\n"
            return

        while True:
            try:
                event = await asyncio.wait_for(queue.get(), timeout=30.0)
                yield f"data: {json.dumps(event)}\n\n"

                if event.get("type") == "workflow_complete":
                    break

            except asyncio.TimeoutError:
                yield f"data: {json.dumps({'type': 'heartbeat'})}\n\n"
            except Exception as e:
                yield f"data: {json.dumps({'type': 'error', 'message': str(e)})}\n\n"
                break

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no"
        }
    )


async def process_workflow_background(workflow_id: str, submission: Dict[str, Any]):
    """Process workflow and push events to queue."""
    queue = demo_state["event_queue"]
    orchestrator = demo_state["orchestrator"]
    orchestrator._lazy_load_agents()

    try:
        # Initialize workflow
        workflow = SubmissionWorkflow(
            submission_id=workflow_id,
            broker_submission=submission
        )
        orchestrator.active_workflows[workflow_id] = workflow

        # Send start event
        await queue.put({
            "type": "workflow_start",
            "workflow_id": workflow_id,
            "insured": submission.get("extracted_application_data", {}).get("named_insured", {}).get("legal_name", "Unknown")
        })

        await asyncio.sleep(0.8)

        # Phase 1: Workflow Initiated
        entry = orchestrator.create_audit_entry(
            action="workflow_initiated",
            input_data={
                "submission_id": workflow_id,
                "broker": submission.get("broker", {}).get("name", "Unknown"),
                "received_date": submission.get("received_date")
            },
            output_data={"status": "intake"},
            rationale="New submission received from broker. Initiating automated processing workflow.",
            confidence=1.0,
            sop_reference="SOP-WC-001, Workflow Entry"
        )
        workflow.add_audit_entry(entry)
        await queue.put({"type": "audit_entry", "entry": format_audit_entry(entry)})
        await asyncio.sleep(1.2)

        # Phase 2: Document Extraction
        await queue.put({"type": "phase_start", "phase": "intake", "description": "Extracting data from broker submission..."})
        await asyncio.sleep(0.8)

        result = await orchestrator._intake_agent.process(submission)
        workflow.extracted_data = result.extracted_data

        entry = orchestrator.create_audit_entry(
            action="document_extraction",
            input_data={
                "document_type": result.document_type,
                "attachment_count": len(submission.get("attachments", []))
            },
            output_data={
                "fields_extracted": len(result.extracted_data),
                "missing_fields": result.missing_fields
            },
            rationale=result.extraction_rationale,
            confidence=result.confidence,
            requires_review=result.confidence < 0.90,
            sop_reference="SOP-WC-001, Step 1-2"
        )
        workflow.add_audit_entry(entry)
        await queue.put({"type": "audit_entry", "entry": format_audit_entry(entry)})
        await asyncio.sleep(1.3)

        # Phase 3: Loss History Analysis
        await queue.put({"type": "phase_start", "phase": "hle", "description": "Analyzing 5-year loss history..."})
        await asyncio.sleep(0.8)

        loss_data = submission.get("loss_runs", {})
        hle_analysis = orchestrator._analyze_loss_history(loss_data)
        workflow.hle_data = hle_analysis

        requires_hle_review = (
            hle_analysis.get("five_year_loss_ratio", 0) > 0.75 or
            hle_analysis.get("has_large_losses", False) or
            hle_analysis.get("has_osha_citations", False)
        )

        entry = orchestrator.create_audit_entry(
            action="loss_history_analysis",
            input_data={
                "policy_years_analyzed": hle_analysis.get("years_analyzed", 0),
                "total_claims": hle_analysis.get("total_claims", 0)
            },
            output_data={
                "five_year_loss_ratio": hle_analysis.get("five_year_loss_ratio"),
                "large_losses_count": hle_analysis.get("large_losses_count", 0),
                "osha_citations": hle_analysis.get("has_osha_citations", False)
            },
            rationale=hle_analysis.get("analysis_summary", "Loss history analysis complete."),
            confidence=0.95 if not requires_hle_review else 0.75,
            requires_review=requires_hle_review,
            sop_reference="SOP-WC-001, Step 8"
        )
        workflow.add_audit_entry(entry)

        if requires_hle_review:
            checkpoint = orchestrator.create_checkpoint(
                checkpoint_type="review",
                trigger_reason=f"Adverse loss history: {hle_analysis.get('large_losses_count', 0)} large losses over $100K, OSHA citations: {'Yes' if hle_analysis.get('has_osha_citations') else 'No'}",
                original_value=hle_analysis
            )
            workflow.add_human_checkpoint(checkpoint)
            await queue.put({"type": "checkpoint", "checkpoint": format_checkpoint(checkpoint)})

        await queue.put({"type": "audit_entry", "entry": format_audit_entry(entry)})
        await asyncio.sleep(1.3)

        # Phase 4: Rating
        await queue.put({"type": "phase_start", "phase": "rating", "description": "Calculating premium and selecting forms..."})
        await asyncio.sleep(0.8)

        sops = await demo_state["mcp"]["document_store"].get_applicable_sops(
            line_of_business="WC",
            state=workflow.extracted_data.get("primary_state", "IL")
        )

        rating_result = await orchestrator._rating_agent.process(
            extracted_data=workflow.extracted_data,
            hle_data=workflow.hle_data,
            sops=sops
        )

        workflow.rating_data = rating_result.rating_output
        workflow.premium_data = rating_result.premium_calculation
        workflow.forms_selected = rating_result.forms_selected

        # Stream each rating decision
        for decision in rating_result.decisions:
            entry = orchestrator.create_audit_entry(
                action=decision.action,
                input_data=decision.inputs,
                output_data=decision.outputs,
                rationale=decision.rationale,
                confidence=decision.confidence,
                requires_review=decision.requires_uw_review,
                sop_reference=decision.sop_reference
            )
            workflow.add_audit_entry(entry)

            if decision.requires_uw_review:
                checkpoint = orchestrator.create_checkpoint(
                    checkpoint_type="approval",
                    trigger_reason=decision.rationale[:200],
                    original_value=decision.outputs
                )
                workflow.add_human_checkpoint(checkpoint)
                await queue.put({"type": "checkpoint", "checkpoint": format_checkpoint(checkpoint)})

            await queue.put({"type": "audit_entry", "entry": format_audit_entry(entry)})
            await asyncio.sleep(0.9)

        # Phase 5: Compliance Validation
        await queue.put({"type": "phase_start", "phase": "compliance", "description": "Validating regulatory compliance..."})
        await asyncio.sleep(0.8)

        compliance_result = await orchestrator._compliance_agent.validate(
            workflow=workflow,
            state=workflow.extracted_data.get("primary_state", "IL")
        )

        workflow.compliance_checks = [check.to_dict() for check in compliance_result.checks]

        entry = orchestrator.create_audit_entry(
            action="regulatory_validation",
            input_data={
                "forms_selected": len(workflow.forms_selected),
                "states_covered": workflow.extracted_data.get("states", [])
            },
            output_data={
                "validation_passed": compliance_result.passed,
                "checks_run": len(compliance_result.checks),
                "checks_passed": len([c for c in compliance_result.checks if c.passed])
            },
            rationale=compliance_result.summary,
            confidence=1.0 if compliance_result.passed else 0.5,
            requires_review=not compliance_result.passed,
            sop_reference="SOP-WC-001, Quality Checkpoints"
        )
        workflow.add_audit_entry(entry)

        await queue.put({"type": "audit_entry", "entry": format_audit_entry(entry)})
        await queue.put({"type": "compliance_checks", "checks": workflow.compliance_checks})
        await asyncio.sleep(1.0)

        # Final status
        if workflow.requires_human_review():
            workflow.status = WorkflowStatus.BLOCKED
        else:
            workflow.status = WorkflowStatus.QUOTE

        entry = orchestrator.create_audit_entry(
            action="workflow_complete",
            input_data={"phases_completed": ["intake", "hle", "rating", "compliance"]},
            output_data={
                "status": workflow.status.value,
                "requires_review": workflow.requires_human_review(),
                "total_audit_entries": len(workflow.audit_log)
            },
            rationale=f"Automated processing complete. Status: {workflow.status.value}. "
                     f"{'Human review required before quote generation.' if workflow.requires_human_review() else 'Ready for quote generation.'}",
            confidence=1.0,
            sop_reference="SOP-WC-001, Workflow Completion"
        )
        workflow.add_audit_entry(entry)

        await queue.put({"type": "audit_entry", "entry": format_audit_entry(entry)})
        await queue.put({"type": "premium_summary", "premium": workflow.premium_data})
        await queue.put({"type": "forms_selected", "forms": workflow.forms_selected})

        # Store workflow
        demo_state["workflows"][workflow_id] = workflow

        # Send completion
        await queue.put({
            "type": "workflow_complete",
            "workflow_id": workflow_id,
            "status": workflow.status.value,
            "summary": workflow.get_summary()
        })

    except Exception as e:
        await queue.put({"type": "error", "message": str(e)})
        import traceback
        traceback.print_exc()

    finally:
        demo_state["processing"] = False


def format_audit_entry(entry: AuditLogEntry) -> Dict[str, Any]:
    """Format audit entry for JSON serialization."""
    return {
        "timestamp": entry.timestamp,
        "agent_id": entry.agent_id,
        "action": entry.action,
        "input_data": entry.input_data,
        "output_data": entry.output_data,
        "decision_rationale": entry.decision_rationale,
        "confidence_score": entry.confidence_score,
        "human_review_required": entry.human_review_required,
        "sop_reference": entry.sop_reference
    }


def format_checkpoint(checkpoint: HumanCheckpoint) -> Dict[str, Any]:
    """Format checkpoint for JSON serialization."""
    return {
        "checkpoint_id": checkpoint.checkpoint_id,
        "checkpoint_type": checkpoint.checkpoint_type,
        "triggered_by": checkpoint.triggered_by,
        "trigger_reason": checkpoint.trigger_reason,
        "timestamp": checkpoint.timestamp,
        "status": checkpoint.status
    }


@app.get("/api/workflow/{workflow_id}")
async def get_workflow(workflow_id: str):
    """Get workflow status and data."""
    workflow = demo_state["workflows"].get(workflow_id)
    if not workflow:
        raise HTTPException(status_code=404, detail="Workflow not found")

    return workflow.to_dict()


@app.post("/api/workflow/{workflow_id}/approve")
async def approve_checkpoint(workflow_id: str, request: ApprovalRequest):
    """Approve a human review checkpoint."""
    workflow = demo_state["workflows"].get(workflow_id)
    if not workflow:
        raise HTTPException(status_code=404, detail="Workflow not found")

    orchestrator = demo_state["orchestrator"]
    success = await orchestrator.approve_checkpoint(
        submission_id=workflow_id,
        checkpoint_id=request.checkpoint_id,
        reviewer=request.reviewer,
        decision=request.decision,
        notes=request.notes
    )

    if success:
        return {
            "status": "approved",
            "workflow_status": workflow.status.value,
            "message": f"Checkpoint {request.checkpoint_id} approved by {request.reviewer}"
        }
    else:
        raise HTTPException(status_code=400, detail="Failed to approve checkpoint")


@app.get("/api/workflow/{workflow_id}/export/{format_type}")
async def export_audit(workflow_id: str, format_type: str = "naic"):
    """Export audit trail in specified format."""
    workflow = demo_state["workflows"].get(workflow_id)
    if not workflow:
        raise HTTPException(status_code=404, detail="Workflow not found")

    exporter = RegulatoryExporter()

    if format_type == "colorado":
        data = exporter.export_colorado_format(workflow)
    elif format_type == "nydfs":
        data = exporter.export_nydfs_format(workflow)
    else:
        data = exporter.export_naic_format(workflow)

    return data


@app.get("/api/metrics")
async def get_metrics():
    """Get dashboard metrics."""
    workflows = demo_state.get("workflows", {})

    total = len(workflows)
    completed = sum(1 for w in workflows.values() if w.status == WorkflowStatus.QUOTE)
    pending_review = sum(1 for w in workflows.values() if w.status == WorkflowStatus.BLOCKED)

    return {
        "submissions_today": max(47, total),
        "auto_processed_rate": 94 if total == 0 else int((completed / max(1, total)) * 100),
        "awaiting_review": max(3, pending_review),
        "avg_processing_time": "12 min",
        "total_workflows": total
    }


if __name__ == "__main__":
    import os
    import uvicorn

    port = int(os.environ.get("PORT", 8000))

    print("\n" + "=" * 60)
    print("  UW Assist - Underwriting Operations Demo Server")
    print("=" * 60)
    print(f"\n  Open http://localhost:{port} in your browser")
    print("  Press Ctrl+C to stop\n")

    uvicorn.run(app, host="0.0.0.0", port=port, log_level="info")
