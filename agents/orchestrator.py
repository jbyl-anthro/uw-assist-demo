"""
ORCHESTRATOR AGENT
==================

Central coordinator for the UW Operations workflow.
Maintains state, routes work, enforces checkpoints.
"""

import json
import uuid
from datetime import datetime
from typing import Dict, List, Optional, Any

from .base import (
    BaseAgent,
    SubmissionWorkflow,
    WorkflowStatus,
    AuditLogEntry,
    HumanCheckpoint
)


class OrchestratorAgent(BaseAgent):
    """
    Main orchestration agent that coordinates subagents
    and maintains workflow state.

    Responsibilities:
    - Route submissions to appropriate processing agents
    - Maintain workflow state across agent transitions
    - Enforce human-in-the-loop checkpoints
    - Generate comprehensive audit trail
    - Handle errors and escalations
    """

    AGENT_ID = "orchestrator_agent"
    AGENT_VERSION = "1.0"

    def __init__(self, mcp_connections: Dict[str, Any], claude_client: Optional[Any] = None):
        super().__init__(mcp_connections, claude_client)
        self.active_workflows: Dict[str, SubmissionWorkflow] = {}
        self._intake_agent = None
        self._rating_agent = None
        self._compliance_agent = None

    def _lazy_load_agents(self):
        """Lazy load subagents to avoid circular imports."""
        if self._intake_agent is None:
            from .intake import IntakeAgent
            from .rating import RatingAgent
            from .compliance import ComplianceAgent

            self._intake_agent = IntakeAgent(self.mcp, self.claude)
            self._rating_agent = RatingAgent(self.mcp, self.claude)
            self._compliance_agent = ComplianceAgent(self.mcp, self.claude)

    async def process_new_submission(
        self,
        submission_id: str,
        raw_input: Dict[str, Any]
    ) -> SubmissionWorkflow:
        """
        Entry point for new broker submissions.
        Routes through intake -> rating -> HLE -> compliance workflow.

        Args:
            submission_id: Unique identifier for this submission
            raw_input: Raw broker submission data (email, attachments, etc.)

        Returns:
            SubmissionWorkflow with complete processing results and audit trail
        """
        self._lazy_load_agents()

        # Initialize workflow
        workflow = SubmissionWorkflow(
            submission_id=submission_id,
            broker_submission=raw_input
        )
        self.active_workflows[submission_id] = workflow

        # Log workflow initiation
        workflow.add_audit_entry(self.create_audit_entry(
            action="workflow_initiated",
            input_data={
                "submission_id": submission_id,
                "broker": raw_input.get("broker", {}),
                "received_date": raw_input.get("received_date")
            },
            output_data={"status": "intake"},
            rationale="New submission received from broker. Initiating automated processing workflow.",
            confidence=1.0,
            sop_reference="SOP-WC-001, Workflow Entry"
        ))

        try:
            # Phase 1: Intake Processing
            workflow = await self._run_intake_phase(workflow)

            # Note: We continue through phases even with review items flagged.
            # Human review is tracked but doesn't block automated processing.
            # Final status reflects whether human sign-off is needed.

            # Phase 2: Loss History Analysis
            workflow = await self._run_hle_phase(workflow)

            # Phase 3: Rating
            workflow = await self._run_rating_phase(workflow)

            # Phase 4: Compliance Validation
            workflow = await self._run_compliance_phase(workflow)

            # Check final status
            if workflow.requires_human_review():
                workflow.status = WorkflowStatus.BLOCKED
            elif any(not check.get("passed") for check in workflow.compliance_checks):
                workflow.status = WorkflowStatus.BLOCKED
            else:
                workflow.status = WorkflowStatus.QUOTE

            # Log completion
            workflow.add_audit_entry(self.create_audit_entry(
                action="workflow_phase_complete",
                input_data={"phases_completed": ["intake", "hle", "rating", "compliance"]},
                output_data={
                    "status": workflow.status.value,
                    "requires_review": workflow.requires_human_review(),
                    "total_audit_entries": len(workflow.audit_log)
                },
                rationale=f"Automated processing complete. Status: {workflow.status.value}. "
                         f"{'Human review required before proceeding.' if workflow.requires_human_review() else 'Ready for quote generation.'}",
                confidence=1.0,
                sop_reference="SOP-WC-001, Workflow Completion"
            ))

        except Exception as e:
            workflow.add_error(
                error_type="processing_error",
                message=str(e),
                details={"phase": workflow.status.value}
            )
            workflow.add_audit_entry(self.create_audit_entry(
                action="workflow_error",
                input_data={"phase": workflow.status.value},
                output_data={"error": str(e)},
                rationale=f"Workflow encountered error during {workflow.status.value} phase. "
                         f"Manual intervention required.",
                confidence=0.0,
                requires_review=True
            ))

        return workflow

    async def _run_intake_phase(self, workflow: SubmissionWorkflow) -> SubmissionWorkflow:
        """
        Invoke the Intake Agent to parse and extract data
        from unstructured broker submission.
        """
        workflow.status = WorkflowStatus.INTAKE

        result = await self._intake_agent.process(workflow.broker_submission)

        workflow.extracted_data = result.extracted_data

        # Add audit entry for intake
        workflow.add_audit_entry(self.create_audit_entry(
            action="document_extraction",
            input_data={
                "document_type": result.document_type,
                "attachment_count": len(workflow.broker_submission.get("attachments", []))
            },
            output_data={
                "fields_extracted": len(result.extracted_data),
                "missing_fields": result.missing_fields,
                "has_ambiguities": len(result.ambiguous_fields) > 0
            },
            rationale=result.extraction_rationale,
            confidence=result.confidence,
            requires_review=result.confidence < 0.90 or len(result.ambiguous_fields) > 0,
            sop_reference="SOP-WC-001, Step 1-2"
        ))

        # Create checkpoint if needed
        if result.confidence < 0.90:
            workflow.add_human_checkpoint(self.create_checkpoint(
                checkpoint_type="review",
                trigger_reason=f"Extraction confidence {result.confidence:.0%} below 90% threshold. "
                              f"Missing fields: {', '.join(result.missing_fields) or 'None'}",
                original_value=result.extracted_data
            ))

        return workflow

    async def _run_hle_phase(self, workflow: SubmissionWorkflow) -> SubmissionWorkflow:
        """
        Analyze loss history from loss runs.
        """
        workflow.status = WorkflowStatus.HLE

        # Get loss run data from submission
        loss_data = workflow.broker_submission.get("loss_runs", {})

        # Perform HLE analysis
        hle_analysis = self._analyze_loss_history(loss_data)
        workflow.hle_data = hle_analysis

        # Determine if review is needed based on loss history
        requires_review = (
            hle_analysis.get("five_year_loss_ratio", 0) > 0.75 or
            hle_analysis.get("has_large_losses", False) or
            hle_analysis.get("has_osha_citations", False)
        )

        workflow.add_audit_entry(self.create_audit_entry(
            action="loss_history_analysis",
            input_data={
                "policy_years_analyzed": hle_analysis.get("years_analyzed", 0),
                "total_claims": hle_analysis.get("total_claims", 0)
            },
            output_data={
                "five_year_loss_ratio": hle_analysis.get("five_year_loss_ratio"),
                "large_losses_count": hle_analysis.get("large_losses_count", 0),
                "osha_citations": hle_analysis.get("has_osha_citations", False),
                "trending": hle_analysis.get("trending_analysis")
            },
            rationale=hle_analysis.get("analysis_summary", "Loss history analysis complete."),
            confidence=0.95 if not requires_review else 0.75,
            requires_review=requires_review,
            sop_reference="SOP-WC-001, Step 8"
        ))

        if requires_review:
            workflow.add_human_checkpoint(self.create_checkpoint(
                checkpoint_type="review",
                trigger_reason=f"Adverse loss history detected. "
                              f"5-year loss ratio: {hle_analysis.get('five_year_loss_ratio', 0):.0%}. "
                              f"Large losses: {hle_analysis.get('large_losses_count', 0)}. "
                              f"OSHA citations: {'Yes' if hle_analysis.get('has_osha_citations') else 'No'}",
                original_value=hle_analysis
            ))

        return workflow

    async def _run_rating_phase(self, workflow: SubmissionWorkflow) -> SubmissionWorkflow:
        """
        Invoke the Rating Agent to populate Duck Creek fields,
        select forms, and calculate premium.
        """
        workflow.status = WorkflowStatus.RATING

        # Load applicable SOPs
        sops = await self.mcp.get("document_store", {}).get_applicable_sops(
            line_of_business=workflow.extracted_data.get("lines_of_business", ["WC"])[0],
            state=workflow.extracted_data.get("primary_state", "IL")
        ) if self.mcp.get("document_store") else []

        result = await self._rating_agent.process(
            extracted_data=workflow.extracted_data,
            hle_data=workflow.hle_data,
            sops=sops
        )

        workflow.rating_data = result.rating_output
        workflow.premium_data = result.premium_calculation
        workflow.forms_selected = result.forms_selected

        # Log each rating decision
        for decision in result.decisions:
            workflow.add_audit_entry(self.create_audit_entry(
                action=decision.action,
                input_data=decision.inputs,
                output_data=decision.outputs,
                rationale=decision.rationale,
                confidence=decision.confidence,
                requires_review=decision.requires_uw_review,
                sop_reference=decision.sop_reference
            ))

            if decision.requires_uw_review:
                workflow.add_human_checkpoint(self.create_checkpoint(
                    checkpoint_type="approval",
                    trigger_reason=decision.rationale,
                    original_value=decision.outputs
                ))

        return workflow

    async def _run_compliance_phase(self, workflow: SubmissionWorkflow) -> SubmissionWorkflow:
        """
        Validate all selections against regulatory requirements
        and forms library.
        """
        result = await self._compliance_agent.validate(
            workflow=workflow,
            state=workflow.extracted_data.get("primary_state", "IL")
        )

        workflow.compliance_checks = [check.to_dict() for check in result.checks]

        workflow.add_audit_entry(self.create_audit_entry(
            action="regulatory_validation",
            input_data={
                "forms_selected": len(workflow.forms_selected),
                "states_covered": workflow.extracted_data.get("states", [])
            },
            output_data={
                "validation_passed": result.passed,
                "checks_run": len(result.checks),
                "checks_passed": len([c for c in result.checks if c.passed])
            },
            rationale=result.summary,
            confidence=1.0 if result.passed else 0.5,
            requires_review=not result.passed,
            sop_reference="SOP-WC-001, Quality Checkpoints"
        ))

        if not result.passed:
            for check in result.checks:
                if not check.passed:
                    workflow.add_human_checkpoint(self.create_checkpoint(
                        checkpoint_type="review",
                        trigger_reason=f"Compliance check failed: {check.check_type}. {check.details}",
                        original_value={"check": check.to_dict()}
                    ))

        return workflow

    def _analyze_loss_history(self, loss_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Analyze loss history data for underwriting decision support.
        """
        if not loss_data:
            return {
                "years_analyzed": 0,
                "total_claims": 0,
                "five_year_loss_ratio": 0,
                "has_large_losses": False,
                "large_losses_count": 0,
                "has_osha_citations": False,
                "trending_analysis": "No loss history available",
                "analysis_summary": "No loss history data provided with submission."
            }

        # Calculate 5-year loss ratio
        loss_by_year = loss_data.get("loss_ratio_by_year", {})
        total_premium = sum(y.get("premium", 0) for y in loss_by_year.values())
        total_incurred = sum(y.get("incurred", 0) for y in loss_by_year.values())
        five_year_loss_ratio = total_incurred / total_premium if total_premium > 0 else 0

        # Identify large losses
        claims = loss_data.get("claims", [])
        large_losses = [c for c in claims if c.get("financials", {}).get("total_incurred", 0) > 100000]

        # Check for OSHA citations
        osha_citations = any(
            c.get("regulatory_involvement", {}).get("osha_citation", False)
            for c in claims
        )

        # Get experience summary
        exp_summary = loss_data.get("experience_summary", {})

        # Build analysis summary
        summary_parts = []

        if five_year_loss_ratio > 0.75:
            summary_parts.append(f"Elevated 5-year loss ratio of {five_year_loss_ratio:.0%}")
        else:
            summary_parts.append(f"Acceptable 5-year loss ratio of {five_year_loss_ratio:.0%}")

        if large_losses:
            summary_parts.append(f"{len(large_losses)} large loss(es) over $100K identified")

        if osha_citations:
            summary_parts.append("OSHA citation(s) present in claims history")

        trending = loss_data.get("trending_analysis", {})
        if trending.get("severity_trend"):
            summary_parts.append(f"Severity trend: {trending.get('severity_trend')}")

        return {
            "years_analyzed": len(loss_by_year),
            "total_claims": len(claims),
            "five_year_loss_ratio": five_year_loss_ratio,
            "total_incurred": exp_summary.get("five_year_totals", {}).get("total_incurred", total_incurred),
            "total_paid": exp_summary.get("five_year_totals", {}).get("total_paid", 0),
            "total_reserves": exp_summary.get("five_year_totals", {}).get("total_reserves", 0),
            "has_large_losses": len(large_losses) > 0,
            "large_losses_count": len(large_losses),
            "large_losses": [
                {
                    "claim_number": c.get("claim_number"),
                    "incurred": c.get("financials", {}).get("total_incurred"),
                    "description": c.get("injury_type")
                }
                for c in large_losses
            ],
            "has_osha_citations": osha_citations,
            "experience_mod_history": exp_summary.get("experience_mod_history", {}),
            "trending_analysis": trending,
            "analysis_summary": ". ".join(summary_parts) + "."
        }

    def get_workflow(self, submission_id: str) -> Optional[SubmissionWorkflow]:
        """Retrieve a workflow by submission ID."""
        return self.active_workflows.get(submission_id)

    def get_all_workflows(self) -> List[SubmissionWorkflow]:
        """Get all active workflows."""
        return list(self.active_workflows.values())

    async def approve_checkpoint(
        self,
        submission_id: str,
        checkpoint_id: str,
        reviewer: str,
        decision: str,
        notes: Optional[str] = None,
        modified_value: Optional[Any] = None
    ) -> bool:
        """
        Record human approval/rejection of a checkpoint.
        """
        workflow = self.active_workflows.get(submission_id)
        if not workflow:
            return False

        for checkpoint in workflow.human_checkpoints:
            if checkpoint.checkpoint_id == checkpoint_id:
                checkpoint.status = decision
                checkpoint.reviewer = reviewer
                checkpoint.decision = decision
                checkpoint.notes = notes
                if modified_value is not None:
                    checkpoint.modified_value = modified_value

                # Update corresponding audit entry
                for entry in workflow.audit_log:
                    if entry.human_review_required and entry.human_decision is None:
                        entry.human_reviewer = reviewer
                        entry.human_decision = decision
                        entry.human_notes = notes
                        break

                # Check if workflow can proceed
                if not workflow.requires_human_review():
                    workflow.status = WorkflowStatus.QUOTE

                return True

        return False
