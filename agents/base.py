"""
Base Agent Infrastructure
=========================

Core types, dataclasses, and utilities shared across all agents.
"""

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Dict, List, Optional, Any
import json


class WorkflowStatus(Enum):
    """Current stage in the underwriting workflow."""
    INTAKE = "intake"
    RATING = "rating"
    HLE = "history_loss_experience"
    PRICING = "pricing"
    QUOTE = "quote"
    BIND = "bind"
    ISSUANCE = "issuance"
    COMPLETE = "complete"
    BLOCKED = "blocked_human_required"
    ERROR = "error"


class AgentConfidenceLevel(Enum):
    """Confidence thresholds for agent decisions."""
    HIGH = 0.95      # Auto-proceed
    MEDIUM = 0.85    # Proceed with logging
    LOW = 0.70       # Flag for review
    UNCERTAIN = 0.50 # Require human decision


@dataclass
class AuditLogEntry:
    """
    Immutable audit log entry for regulatory compliance.

    Captures every AI decision with full transparency for
    NAIC Model Bulletin and state regulatory requirements.
    """
    timestamp: str
    agent_id: str
    action: str
    input_data: Dict[str, Any]
    output_data: Dict[str, Any]
    decision_rationale: str
    confidence_score: float
    human_review_required: bool
    sop_reference: Optional[str] = None
    human_reviewer: Optional[str] = None
    human_decision: Optional[str] = None
    human_notes: Optional[str] = None
    processing_time_ms: Optional[int] = None

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for serialization."""
        return {
            "timestamp": self.timestamp,
            "agent_id": self.agent_id,
            "action": self.action,
            "input_data": self.input_data,
            "output_data": self.output_data,
            "decision_rationale": self.decision_rationale,
            "confidence_score": self.confidence_score,
            "human_review_required": self.human_review_required,
            "sop_reference": self.sop_reference,
            "human_reviewer": self.human_reviewer,
            "human_decision": self.human_decision,
            "human_notes": self.human_notes,
            "processing_time_ms": self.processing_time_ms,
        }

    def to_regulatory_format(self) -> Dict[str, Any]:
        """
        Format for NAIC Model Bulletin compliance.

        Key requirements addressed:
        - AI system identification
        - Decision transparency
        - Human oversight documentation
        - Data inputs used
        """
        return {
            "timestamp_utc": self.timestamp,
            "ai_system_id": self.agent_id,
            "action_taken": self.action,
            "data_inputs_used": list(self.input_data.keys()) if self.input_data else [],
            "decision_explanation": self.decision_rationale,
            "model_confidence": self.confidence_score,
            "sop_compliance": {
                "reference": self.sop_reference,
                "followed": self.sop_reference is not None
            },
            "human_oversight": {
                "required": self.human_review_required,
                "reviewer": self.human_reviewer,
                "final_decision": self.human_decision,
                "notes": self.human_notes
            },
            "performance": {
                "processing_time_ms": self.processing_time_ms
            }
        }


@dataclass
class HumanCheckpoint:
    """Records a human intervention point in the workflow."""
    checkpoint_id: str
    checkpoint_type: str  # "review", "approval", "override"
    triggered_by: str
    trigger_reason: str
    timestamp: str
    status: str = "pending"  # "pending", "approved", "rejected", "modified"
    reviewer: Optional[str] = None
    decision: Optional[str] = None
    notes: Optional[str] = None
    original_value: Optional[Any] = None
    modified_value: Optional[Any] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "checkpoint_id": self.checkpoint_id,
            "checkpoint_type": self.checkpoint_type,
            "triggered_by": self.triggered_by,
            "trigger_reason": self.trigger_reason,
            "timestamp": self.timestamp,
            "status": self.status,
            "reviewer": self.reviewer,
            "decision": self.decision,
            "notes": self.notes,
            "original_value": self.original_value,
            "modified_value": self.modified_value,
        }


@dataclass
class SubmissionWorkflow:
    """
    Tracks a single submission through the entire underwriting workflow.

    This is the central state object that gets passed between agents
    and accumulates audit trail entries as processing proceeds.
    """
    submission_id: str
    broker_submission: Dict[str, Any]
    status: WorkflowStatus = WorkflowStatus.INTAKE
    extracted_data: Dict[str, Any] = field(default_factory=dict)
    rating_data: Dict[str, Any] = field(default_factory=dict)
    hle_data: Dict[str, Any] = field(default_factory=dict)
    premium_data: Dict[str, Any] = field(default_factory=dict)
    compliance_checks: List[Dict[str, Any]] = field(default_factory=list)
    forms_selected: List[Dict[str, Any]] = field(default_factory=list)
    audit_log: List[AuditLogEntry] = field(default_factory=list)
    human_checkpoints: List[HumanCheckpoint] = field(default_factory=list)
    errors: List[Dict[str, Any]] = field(default_factory=list)
    created_at: str = field(default_factory=lambda: datetime.utcnow().isoformat())
    updated_at: str = field(default_factory=lambda: datetime.utcnow().isoformat())

    def add_audit_entry(self, entry: AuditLogEntry) -> None:
        """Append to immutable audit trail."""
        self.audit_log.append(entry)
        self.updated_at = datetime.utcnow().isoformat()

    def add_human_checkpoint(self, checkpoint: HumanCheckpoint) -> None:
        """Add a human review checkpoint."""
        self.human_checkpoints.append(checkpoint)
        self.updated_at = datetime.utcnow().isoformat()

    def add_error(self, error_type: str, message: str, details: Optional[Dict] = None) -> None:
        """Record an error in the workflow."""
        self.errors.append({
            "timestamp": datetime.utcnow().isoformat(),
            "error_type": error_type,
            "message": message,
            "details": details or {}
        })
        self.status = WorkflowStatus.ERROR
        self.updated_at = datetime.utcnow().isoformat()

    def requires_human_review(self) -> bool:
        """Check if any pending items need human attention."""
        return any(
            entry.human_review_required and entry.human_decision is None
            for entry in self.audit_log
        )

    def get_pending_checkpoints(self) -> List[HumanCheckpoint]:
        """Get all checkpoints awaiting human review."""
        return [cp for cp in self.human_checkpoints if cp.status == "pending"]

    def get_regulatory_audit_trail(self) -> List[Dict[str, Any]]:
        """Export full audit trail in regulatory-compliant format."""
        return [entry.to_regulatory_format() for entry in self.audit_log]

    def get_summary(self) -> Dict[str, Any]:
        """Get workflow summary for dashboard display."""
        return {
            "submission_id": self.submission_id,
            "status": self.status.value,
            "insured_name": self.extracted_data.get("named_insured", {}).get("legal_name", "Unknown"),
            "lines_of_business": self.extracted_data.get("lines_of_business", []),
            "total_premium": self.premium_data.get("total_premium"),
            "audit_entries": len(self.audit_log),
            "pending_reviews": len(self.get_pending_checkpoints()),
            "requires_human_review": self.requires_human_review(),
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }

    def to_dict(self) -> Dict[str, Any]:
        """Full serialization for storage/export."""
        return {
            "submission_id": self.submission_id,
            "broker_submission": self.broker_submission,
            "status": self.status.value,
            "extracted_data": self.extracted_data,
            "rating_data": self.rating_data,
            "hle_data": self.hle_data,
            "premium_data": self.premium_data,
            "compliance_checks": self.compliance_checks,
            "forms_selected": self.forms_selected,
            "audit_log": [e.to_dict() for e in self.audit_log],
            "human_checkpoints": [c.to_dict() for c in self.human_checkpoints],
            "errors": self.errors,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


class BaseAgent:
    """
    Base class for all agents in the system.

    Provides common functionality for:
    - MCP server connections
    - Audit logging
    - Claude API interaction
    - Error handling
    """

    AGENT_ID: str = "base_agent"
    AGENT_VERSION: str = "1.0"

    def __init__(self, mcp_connections: Dict[str, Any], claude_client: Optional[Any] = None):
        self.mcp = mcp_connections
        self.claude = claude_client

    def get_agent_id(self) -> str:
        """Return versioned agent identifier."""
        return f"{self.AGENT_ID}_v{self.AGENT_VERSION}"

    def create_audit_entry(
        self,
        action: str,
        input_data: Dict[str, Any],
        output_data: Dict[str, Any],
        rationale: str,
        confidence: float,
        requires_review: bool = False,
        sop_reference: Optional[str] = None,
        processing_time_ms: Optional[int] = None
    ) -> AuditLogEntry:
        """Create a standardized audit log entry."""
        return AuditLogEntry(
            timestamp=datetime.utcnow().isoformat(),
            agent_id=self.get_agent_id(),
            action=action,
            input_data=input_data,
            output_data=output_data,
            decision_rationale=rationale,
            confidence_score=confidence,
            human_review_required=requires_review,
            sop_reference=sop_reference,
            processing_time_ms=processing_time_ms
        )

    def create_checkpoint(
        self,
        checkpoint_type: str,
        trigger_reason: str,
        original_value: Optional[Any] = None
    ) -> HumanCheckpoint:
        """Create a human review checkpoint."""
        import uuid
        return HumanCheckpoint(
            checkpoint_id=str(uuid.uuid4())[:8],
            checkpoint_type=checkpoint_type,
            triggered_by=self.get_agent_id(),
            trigger_reason=trigger_reason,
            timestamp=datetime.utcnow().isoformat(),
            original_value=original_value
        )

    async def call_claude(self, prompt: str, system_prompt: Optional[str] = None) -> str:
        """
        Call Claude API for agent reasoning.

        In production, this would use the Anthropic SDK.
        For demo purposes, returns simulated responses.
        """
        if self.claude:
            # Real API call
            messages = [{"role": "user", "content": prompt}]
            response = await self.claude.messages.create(
                model="claude-sonnet-4-20250514",
                max_tokens=4096,
                system=system_prompt or "",
                messages=messages
            )
            return response.content[0].text
        else:
            # Demo mode - return placeholder
            return '{"demo_mode": true, "message": "Claude API not configured"}'
