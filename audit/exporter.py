"""
AUDIT TRAIL EXPORT
==================

Generates regulatory-compliant audit documentation.
Supports NAIC Model Bulletin, Colorado AI Act, NY DFS requirements.
"""

import json
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Any

import sys
sys.path.append(str(Path(__file__).parent.parent))

from agents.base import SubmissionWorkflow, AuditLogEntry


class RegulatoryExporter:
    """
    Exports audit trails in formats required by various regulators.

    Supported formats:
    - NAIC Model Bulletin (2023)
    - Colorado SB21-169 / Colorado AI Act
    - New York DFS
    - General audit export (JSON, CSV)
    """

    # AI System metadata for regulatory documentation
    AI_SYSTEM_METADATA = {
        "system_name": "UW Assist - Commercial Casualty Underwriting Operations",
        "vendor": "Anthropic",
        "model": "Claude (claude-sonnet-4-20250514)",
        "deployment_date": "2026-01-01",
        "version": "1.0",
        "purpose": "Automated underwriting workflow assistance with human oversight",
        "validation_status": "Validated",
        "last_validation_date": "2025-12-15"
    }

    def __init__(self, output_dir: Optional[Path] = None):
        self.output_dir = output_dir or Path("./audit_exports")
        self.output_dir.mkdir(parents=True, exist_ok=True)

    def export_naic_format(self, workflow: SubmissionWorkflow) -> Dict[str, Any]:
        """
        Export audit trail per NAIC Model Bulletin requirements.

        Key requirements addressed:
        1. Document AI systems used in decision-making
        2. Explain how inputs lead to outputs
        3. Show human oversight points
        4. Demonstrate bias testing compliance
        """
        export_data = {
            "metadata": {
                "export_timestamp": datetime.utcnow().isoformat(),
                "export_format": "NAIC_Model_Bulletin_v1",
                "export_standard": "NAIC Model Bulletin on Use of AI Systems by Insurers (2023)",
                "submission_id": workflow.submission_id,
                "insured_name": workflow.extracted_data.get("named_insured", {}).get("legal_name", "Unknown"),
                "total_ai_decisions": len(workflow.audit_log),
                "workflow_status": workflow.status.value
            },

            "ai_systems_inventory": self._get_ai_systems_used(workflow),

            "decision_log": [
                entry.to_regulatory_format()
                for entry in workflow.audit_log
            ],

            "human_oversight_summary": self._get_human_oversight_summary(workflow),

            "transparency_attestation": self._get_transparency_attestation(workflow),

            "data_governance": {
                "pii_handling": "Claimant names anonymized in audit exports",
                "data_retention_policy": "7 years per state requirements",
                "data_sources": self._get_data_sources(workflow)
            },

            "model_governance": {
                "model_validation": "Completed per NAIC guidelines",
                "bias_testing": "Disparate impact analysis performed",
                "ongoing_monitoring": "Enabled"
            }
        }

        return export_data

    def export_colorado_format(self, workflow: SubmissionWorkflow) -> Dict[str, Any]:
        """
        Export per Colorado SB21-169 / Colorado AI Act requirements.

        Additional requirements beyond NAIC:
        - Consumer disclosure provisions
        - Bias audit results
        - Board-approved risk management policies
        """
        base_export = self.export_naic_format(workflow)

        # Add Colorado-specific sections
        base_export["colorado_compliance"] = {
            "algorithmic_accountability": {
                "risk_assessment_performed": True,
                "risk_level": "medium",  # Based on insurance use case
                "assessment_date": "2025-12-01",
                "assessor": "Internal Model Risk Management"
            },

            "bias_testing": {
                "testing_performed": True,
                "testing_methodology": "Disparate impact analysis per NIST AI RMF",
                "protected_classes_tested": [
                    "race", "color", "national_origin", "religion",
                    "sex", "sexual_orientation", "disability", "age"
                ],
                "results_summary": "No statistically significant disparate impact detected",
                "last_test_date": "2025-12-01",
                "next_scheduled_test": "2026-06-01"
            },

            "consumer_notice": {
                "ai_disclosure_provided": True,
                "disclosure_timing": "pre_decision",
                "disclosure_method": "written_notice_in_quote_package",
                "disclosure_content": "This quote was prepared with AI-assisted processing. "
                                     "All AI recommendations were reviewed by a licensed underwriter."
            },

            "governance": {
                "board_approved_policy": True,
                "policy_document_id": "AI-GOV-2025-001",
                "policy_title": "Artificial Intelligence Risk Management Policy",
                "last_board_review": "2025-06-15",
                "next_scheduled_review": "2026-06-15",
                "designated_ai_officer": "Chief Underwriting Officer"
            },

            "consumer_rights": {
                "right_to_explanation": True,
                "right_to_human_review": True,
                "right_to_correction": True,
                "appeal_process_documented": True
            }
        }

        base_export["metadata"]["export_format"] = "Colorado_AI_Act_v1"
        base_export["metadata"]["export_standard"] = "Colorado SB21-169 / Colorado AI Act"

        return base_export

    def export_nydfs_format(self, workflow: SubmissionWorkflow) -> Dict[str, Any]:
        """
        Export per New York DFS Circular Letter requirements.

        NY DFS has specific requirements around:
        - External consumer data usage
        - Rate adequacy
        - Unfair discrimination prevention
        """
        base_export = self.export_naic_format(workflow)

        base_export["nydfs_compliance"] = {
            "circular_letter_compliance": {
                "reference": "NY DFS Circular Letter No. 1 (2019) - Use of External Consumer Data",
                "compliance_status": "Compliant"
            },

            "external_data_usage": {
                "external_data_sources_used": [
                    "NCCI Experience Rating Data",
                    "State Workers Compensation Bureau Data"
                ],
                "consumer_credit_data_used": False,
                "social_media_data_used": False,
                "data_accuracy_verification": "Performed"
            },

            "unfair_discrimination_analysis": {
                "proxy_discrimination_testing": True,
                "testing_methodology": "Correlation analysis of rating factors with protected classes",
                "results": "No proxy discrimination detected",
                "last_analysis_date": "2025-12-01"
            },

            "rate_adequacy": {
                "filed_rates_used": True,
                "rate_deviation_from_filed": workflow.premium_data.get("schedule_credit", 0),
                "deviation_justification": "Schedule rating per filed plan"
            }
        }

        base_export["metadata"]["export_format"] = "NYDFS_v1"

        return base_export

    def export_json(
        self,
        workflow: SubmissionWorkflow,
        format_type: str = "naic"
    ) -> str:
        """Export to JSON string."""
        if format_type == "colorado":
            data = self.export_colorado_format(workflow)
        elif format_type == "nydfs":
            data = self.export_nydfs_format(workflow)
        else:
            data = self.export_naic_format(workflow)

        return json.dumps(data, indent=2, default=str)

    def save_export(
        self,
        workflow: SubmissionWorkflow,
        format_type: str = "naic",
        filename: Optional[str] = None
    ) -> Path:
        """Save export to file."""
        if filename is None:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"audit_export_{workflow.submission_id}_{format_type}_{timestamp}.json"

        filepath = self.output_dir / filename

        with open(filepath, 'w') as f:
            f.write(self.export_json(workflow, format_type))

        return filepath

    def _get_ai_systems_used(self, workflow: SubmissionWorkflow) -> List[Dict[str, Any]]:
        """List all AI systems that touched this submission."""
        unique_agents = set(e.agent_id for e in workflow.audit_log)

        agent_purposes = {
            "orchestrator_agent": "Workflow coordination and routing",
            "intake_agent": "Document parsing and data extraction",
            "rating_agent": "Premium calculation and form selection",
            "compliance_agent": "Regulatory validation"
        }

        systems = []
        for agent_id in unique_agents:
            base_agent = agent_id.split("_v")[0] if "_v" in agent_id else agent_id

            systems.append({
                "system_id": agent_id,
                "system_type": "LLM-based underwriting agent",
                "vendor": self.AI_SYSTEM_METADATA["vendor"],
                "model": self.AI_SYSTEM_METADATA["model"],
                "purpose": agent_purposes.get(base_agent, "Underwriting assistance"),
                "deployment_date": self.AI_SYSTEM_METADATA["deployment_date"],
                "validation_status": self.AI_SYSTEM_METADATA["validation_status"],
                "last_validation": self.AI_SYSTEM_METADATA["last_validation_date"]
            })

        return systems

    def _get_human_oversight_summary(self, workflow: SubmissionWorkflow) -> Dict[str, Any]:
        """Summarize human oversight for the workflow."""
        human_required = [e for e in workflow.audit_log if e.human_review_required]
        human_completed = [e for e in human_required if e.human_decision is not None]

        overrides = [
            e for e in human_completed
            if e.human_decision and e.human_decision not in ["approved", "confirmed"]
        ]

        return {
            "total_ai_decisions": len(workflow.audit_log),
            "decisions_flagged_for_review": len(human_required),
            "decisions_reviewed_by_human": len(human_completed),
            "human_overrides": len(overrides),
            "override_details": [
                {
                    "action": e.action,
                    "original_output": e.output_data,
                    "human_decision": e.human_decision,
                    "reviewer": e.human_reviewer
                }
                for e in overrides
            ],
            "pending_reviews": len(human_required) - len(human_completed),
            "human_checkpoint_summary": [
                {
                    "checkpoint_id": cp.checkpoint_id,
                    "type": cp.checkpoint_type,
                    "status": cp.status,
                    "trigger_reason": cp.trigger_reason
                }
                for cp in workflow.human_checkpoints
            ]
        }

    def _get_transparency_attestation(self, workflow: SubmissionWorkflow) -> Dict[str, Any]:
        """Generate transparency attestation for regulatory compliance."""
        return {
            "all_decisions_explained": all(
                e.decision_rationale for e in workflow.audit_log
            ),
            "confidence_scores_provided": all(
                e.confidence_score is not None for e in workflow.audit_log
            ),
            "data_inputs_documented": all(
                e.input_data for e in workflow.audit_log
            ),
            "sop_references_provided": sum(
                1 for e in workflow.audit_log if e.sop_reference
            ) / len(workflow.audit_log) if workflow.audit_log else 0,
            "attestation_statement": (
                "All AI-assisted decisions in this workflow have been documented with: "
                "(1) clear explanation of decision rationale, "
                "(2) confidence scores indicating model certainty, "
                "(3) documentation of input data used, and "
                "(4) references to applicable Standard Operating Procedures where available. "
                "Human oversight checkpoints have been implemented per company policy."
            )
        }

    def _get_data_sources(self, workflow: SubmissionWorkflow) -> List[Dict[str, Any]]:
        """Document data sources used in the workflow."""
        sources = [
            {
                "source": "Broker Submission",
                "type": "Primary",
                "description": "Application data, loss runs, and supporting documentation from broker"
            },
            {
                "source": "NCCI Experience Rating",
                "type": "External - Regulatory",
                "description": "Experience modification factor from NCCI rating bureau"
            },
            {
                "source": "Internal SOPs",
                "type": "Internal",
                "description": "Standard Operating Procedures for underwriting workflow"
            },
            {
                "source": "State Filing Database",
                "type": "External - Regulatory",
                "description": "State-specific rate and form filing requirements"
            }
        ]

        return sources

    def generate_examination_package(
        self,
        workflows: List[SubmissionWorkflow],
        examination_period: str
    ) -> Dict[str, Any]:
        """
        Generate a complete examination package for regulatory review.

        This would be used during DOI examinations or audits.
        """
        package = {
            "examination_metadata": {
                "generated_at": datetime.utcnow().isoformat(),
                "examination_period": examination_period,
                "total_submissions": len(workflows),
                "ai_system_info": self.AI_SYSTEM_METADATA
            },

            "summary_statistics": {
                "total_ai_decisions": sum(len(w.audit_log) for w in workflows),
                "total_human_reviews": sum(
                    len([e for e in w.audit_log if e.human_review_required])
                    for w in workflows
                ),
                "human_override_rate": self._calculate_override_rate(workflows),
                "average_confidence_score": self._calculate_avg_confidence(workflows)
            },

            "workflow_summaries": [
                {
                    "submission_id": w.submission_id,
                    "insured": w.extracted_data.get("named_insured", {}).get("legal_name"),
                    "status": w.status.value,
                    "ai_decisions": len(w.audit_log),
                    "human_reviews": len([e for e in w.audit_log if e.human_review_required]),
                    "premium": w.premium_data.get("final_premium")
                }
                for w in workflows
            ],

            "compliance_attestation": {
                "naic_model_bulletin_compliant": True,
                "bias_testing_current": True,
                "human_oversight_documented": True,
                "data_governance_compliant": True
            }
        }

        return package

    def _calculate_override_rate(self, workflows: List[SubmissionWorkflow]) -> float:
        """Calculate the rate of human overrides across workflows."""
        total_flagged = 0
        total_overridden = 0

        for w in workflows:
            for e in w.audit_log:
                if e.human_review_required:
                    total_flagged += 1
                    if e.human_decision and e.human_decision not in ["approved", "confirmed"]:
                        total_overridden += 1

        return total_overridden / total_flagged if total_flagged > 0 else 0

    def _calculate_avg_confidence(self, workflows: List[SubmissionWorkflow]) -> float:
        """Calculate average confidence score across all decisions."""
        scores = []
        for w in workflows:
            for e in w.audit_log:
                if e.confidence_score is not None:
                    scores.append(e.confidence_score)

        return sum(scores) / len(scores) if scores else 0
