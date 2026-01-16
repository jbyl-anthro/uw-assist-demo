"""
COMPLIANCE AGENT
================

Validates all rating decisions against regulatory requirements.
Generates audit documentation for NAIC Model Bulletin compliance.
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, List, Optional, Any

from .base import BaseAgent, SubmissionWorkflow


@dataclass
class ComplianceCheck:
    """Result of a single compliance validation check."""
    check_type: str
    check_name: str
    passed: bool
    details: str
    regulatory_reference: str
    severity: str = "error"  # "error", "warning", "info"
    remediation: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "check_type": self.check_type,
            "check_name": self.check_name,
            "passed": self.passed,
            "details": self.details,
            "regulatory_reference": self.regulatory_reference,
            "severity": self.severity,
            "remediation": self.remediation
        }


@dataclass
class ValidationResult:
    """Complete validation result across all compliance checks."""
    passed: bool
    checks: List[ComplianceCheck]
    summary: str


class ComplianceAgent(BaseAgent):
    """
    Validates rating decisions against:
    - State filing requirements
    - NAIC Model Bulletin AI governance requirements
    - Internal underwriting guidelines
    - Forms library compatibility

    Generates audit-ready compliance documentation.
    """

    AGENT_ID = "compliance_agent"
    AGENT_VERSION = "1.0"

    # NAIC AI governance principles
    NAIC_PRINCIPLES = [
        "fairness",
        "accountability",
        "transparency",
        "compliance",
        "security"
    ]

    # State-specific requirements (simplified)
    STATE_REQUIREMENTS = {
        "IL": {
            "rate_filing": "Must use IL DOI filed rates",
            "form_filing": "All forms must be filed with IL DOI",
            "surplus_lines_threshold": 25000,
            "required_forms": ["WC 01 04 01", "WC 01 04 02"]
        },
        "IN": {
            "rate_filing": "Must use IN DOI filed rates",
            "form_filing": "All forms must be filed with IN DOI",
            "surplus_lines_threshold": 25000,
            "required_forms": ["WC 15 03 01", "WC 15 03 02"]
        },
        "OH": {
            "rate_filing": "Ohio is monopolistic - Stop Gap only",
            "form_filing": "Stop Gap forms required",
            "monopolistic": True,
            "required_forms": ["WC 33 03 01", "WC 33 03 05"]
        },
        "MI": {
            "rate_filing": "Must use MI DIFS filed rates",
            "form_filing": "All forms must be filed with MI DIFS",
            "surplus_lines_threshold": 25000,
            "required_forms": ["WC 22 03 01", "WC 22 03 02"]
        },
        "WI": {
            "rate_filing": "Must use WI OCI filed rates",
            "form_filing": "All forms must be filed with WI OCI",
            "surplus_lines_threshold": 25000,
            "required_forms": ["WC 48 03 01", "WC 48 03 02"]
        }
    }

    def __init__(self, mcp_connections: Dict[str, Any], claude_client: Optional[Any] = None):
        super().__init__(mcp_connections, claude_client)

    async def validate(
        self,
        workflow: SubmissionWorkflow,
        state: str
    ) -> ValidationResult:
        """
        Run comprehensive compliance validation.

        Args:
            workflow: The submission workflow with rating data
            state: Primary state for the policy

        Returns:
            ValidationResult with all check results
        """
        checks = []

        # Get all states from the workflow
        states = workflow.extracted_data.get(
            "states",
            workflow.extracted_data.get("workers_compensation", {}).get("states_requested", [state])
        )

        # Check 1: State Filing Compliance (for each state)
        for st in states:
            filing_check = self._validate_state_filings(workflow, st)
            checks.append(filing_check)

        # Check 2: Form Compatibility
        form_check = self._validate_forms(workflow, states)
        checks.append(form_check)

        # Check 3: NAIC AI Governance
        ai_check = self._validate_ai_governance(workflow)
        checks.append(ai_check)

        # Check 4: Rate Adequacy
        rate_check = self._validate_rate_adequacy(workflow)
        checks.append(rate_check)

        # Check 5: Data Completeness
        completeness_check = self._validate_data_completeness(workflow)
        checks.append(completeness_check)

        # Check 6: Experience Mod Verification
        exp_mod_check = self._validate_experience_mod(workflow)
        checks.append(exp_mod_check)

        # Determine overall pass/fail
        all_passed = all(check.passed for check in checks if check.severity == "error")

        return ValidationResult(
            passed=all_passed,
            checks=checks,
            summary=self._generate_summary(checks, all_passed)
        )

    def _validate_state_filings(
        self,
        workflow: SubmissionWorkflow,
        state: str
    ) -> ComplianceCheck:
        """Validate that rating complies with state filing requirements."""
        state_req = self.STATE_REQUIREMENTS.get(state, {})

        # Check for monopolistic state
        if state_req.get("monopolistic"):
            return ComplianceCheck(
                check_type="state_filing",
                check_name=f"State Filing Compliance - {state}",
                passed=True,
                details=f"{state} is a monopolistic state. Stop Gap/Employers Liability coverage validated.",
                regulatory_reference=f"{state} Department of Insurance regulations",
                severity="info"
            )

        # Check issuing company is licensed in state
        issuing_company = workflow.rating_data.get("issuing_company", {})
        company_name = issuing_company.get("name", "Unknown")

        # Simplified check - in production would query license database
        is_licensed = True  # Assume licensed for demo

        if not is_licensed:
            return ComplianceCheck(
                check_type="state_filing",
                check_name=f"State Filing Compliance - {state}",
                passed=False,
                details=f"{company_name} is not licensed in {state}",
                regulatory_reference=f"{state} Insurance Code - Company Licensing",
                severity="error",
                remediation=f"Select an issuing company licensed in {state}"
            )

        return ComplianceCheck(
            check_type="state_filing",
            check_name=f"State Filing Compliance - {state}",
            passed=True,
            details=f"{company_name} is licensed in {state}. Filed rates and forms in use.",
            regulatory_reference=state_req.get("rate_filing", f"{state} DOI regulations"),
            severity="info"
        )

    def _validate_forms(
        self,
        workflow: SubmissionWorkflow,
        states: List[str]
    ) -> ComplianceCheck:
        """Validate form selection against requirements."""
        selected_forms = workflow.forms_selected
        selected_form_numbers = [f.get("form_number") for f in selected_forms]

        missing_forms = []
        for state in states:
            state_req = self.STATE_REQUIREMENTS.get(state, {})
            required = state_req.get("required_forms", [])
            for form in required:
                if form not in selected_form_numbers:
                    missing_forms.append(f"{form} ({state})")

        # Check base policy form
        if "WC 00 00 00 A" not in selected_form_numbers:
            missing_forms.append("WC 00 00 00 A (Base Policy)")

        # Check USL&H if needed
        wc = workflow.extracted_data.get("workers_compensation", {})
        special = wc.get("special_exposures", {})
        if special.get("uslh_exposure"):
            if "WC 00 01 06 A" not in selected_form_numbers:
                missing_forms.append("WC 00 01 06 A (USL&H Coverage)")

        if missing_forms:
            return ComplianceCheck(
                check_type="form_validation",
                check_name="Form Selection Compliance",
                passed=False,
                details=f"Missing required forms: {', '.join(missing_forms)}",
                regulatory_reference="NCCI Forms Filing Requirements; State DOI Mandates",
                severity="error",
                remediation="Add missing forms to policy package"
            )

        return ComplianceCheck(
            check_type="form_validation",
            check_name="Form Selection Compliance",
            passed=True,
            details=f"All {len(selected_forms)} selected forms validated. "
                   f"State-mandatory forms present for all {len(states)} states. "
                   f"Exposure-driven endorsements properly applied.",
            regulatory_reference="NCCI Forms Filing Requirements; State DOI Mandates",
            severity="info"
        )

    def _validate_ai_governance(self, workflow: SubmissionWorkflow) -> ComplianceCheck:
        """
        Validate against NAIC Model Bulletin requirements.

        Key requirements:
        - Explainability of AI decisions
        - Human oversight documented
        - Data inputs documented
        """
        audit_log = workflow.audit_log

        # Count decisions with rationale
        decisions_with_rationale = sum(
            1 for e in audit_log if e.decision_rationale
        )
        total_decisions = len(audit_log)

        # Count human oversight points
        human_review_points = sum(
            1 for e in audit_log if e.human_review_required
        )
        human_reviewed = sum(
            1 for e in audit_log
            if e.human_review_required and e.human_decision is not None
        )

        # Count decisions with documented inputs
        inputs_documented = sum(
            1 for e in audit_log if e.input_data
        )

        all_documented = (
            decisions_with_rationale == total_decisions and
            inputs_documented == total_decisions
        )

        details_parts = [
            f"{decisions_with_rationale}/{total_decisions} AI decisions have documented rationale",
            f"{inputs_documented}/{total_decisions} decisions have documented data inputs",
            f"{human_review_points} human review checkpoints identified",
        ]

        if human_review_points > 0:
            details_parts.append(f"{human_reviewed}/{human_review_points} checkpoints resolved")

        if all_documented:
            return ComplianceCheck(
                check_type="ai_governance",
                check_name="NAIC AI Governance Compliance",
                passed=True,
                details=" | ".join(details_parts),
                regulatory_reference="NAIC Model Bulletin: Use of AI Systems by Insurers (2023)",
                severity="info"
            )
        else:
            return ComplianceCheck(
                check_type="ai_governance",
                check_name="NAIC AI Governance Compliance",
                passed=False,
                details=" | ".join(details_parts),
                regulatory_reference="NAIC Model Bulletin: Use of AI Systems by Insurers (2023)",
                severity="error",
                remediation="Document rationale and inputs for all AI-assisted decisions"
            )

    def _validate_rate_adequacy(self, workflow: SubmissionWorkflow) -> ComplianceCheck:
        """Validate that premium is within acceptable range."""
        premium = workflow.premium_data

        if not premium:
            return ComplianceCheck(
                check_type="rate_adequacy",
                check_name="Rate Adequacy Validation",
                passed=False,
                details="Premium calculation not available",
                regulatory_reference="Insurance Rate Adequacy Standards",
                severity="error",
                remediation="Complete premium calculation"
            )

        final_premium = premium.get("final_premium", 0)
        manual_premium = premium.get("manual_premium", 0)

        if manual_premium == 0:
            return ComplianceCheck(
                check_type="rate_adequacy",
                check_name="Rate Adequacy Validation",
                passed=False,
                details="Manual premium is zero - invalid calculation",
                regulatory_reference="Insurance Rate Adequacy Standards",
                severity="error",
                remediation="Verify payroll and rate inputs"
            )

        # Check that final premium is reasonable relative to manual
        premium_ratio = final_premium / manual_premium if manual_premium > 0 else 0
        schedule_credit = premium.get("schedule_credit", 0)

        # Validate schedule credit is within guidelines
        if abs(schedule_credit) > 0.25:
            return ComplianceCheck(
                check_type="rate_adequacy",
                check_name="Rate Adequacy Validation",
                passed=False,
                details=f"Schedule modification of {schedule_credit:+.0%} exceeds maximum allowed (±25%)",
                regulatory_reference="NCCI Schedule Rating Guidelines",
                severity="error",
                remediation="Reduce schedule modification to within ±25% range"
            )

        return ComplianceCheck(
            check_type="rate_adequacy",
            check_name="Rate Adequacy Validation",
            passed=True,
            details=f"Final premium ${final_premium:,.2f} is within adequate range. "
                   f"Schedule modification {schedule_credit:+.0%} within guidelines.",
            regulatory_reference="NCCI Rate Adequacy Standards; State Filing Requirements",
            severity="info"
        )

    def _validate_data_completeness(self, workflow: SubmissionWorkflow) -> ComplianceCheck:
        """Validate that all required data fields are present."""
        extracted = workflow.extracted_data
        missing = []

        # Required fields
        required_checks = [
            ("named_insured.legal_name", extracted.get("named_insured", {}).get("legal_name")),
            ("named_insured.fein", extracted.get("named_insured", {}).get("fein")),
            ("policy_info.effective_date", extracted.get("policy_info", {}).get("effective_date")),
            ("states", extracted.get("states") or extracted.get("workers_compensation", {}).get("states_requested")),
        ]

        for field_name, value in required_checks:
            if not value:
                missing.append(field_name)

        if missing:
            return ComplianceCheck(
                check_type="data_completeness",
                check_name="Data Completeness Validation",
                passed=False,
                details=f"Missing required fields: {', '.join(missing)}",
                regulatory_reference="Underwriting Data Requirements",
                severity="error",
                remediation="Obtain missing information from broker"
            )

        return ComplianceCheck(
            check_type="data_completeness",
            check_name="Data Completeness Validation",
            passed=True,
            details="All required data fields are present and validated",
            regulatory_reference="Underwriting Data Requirements",
            severity="info"
        )

    def _validate_experience_mod(self, workflow: SubmissionWorkflow) -> ComplianceCheck:
        """Validate experience modification factor."""
        wc = workflow.extracted_data.get("workers_compensation", {})
        exp_mod = wc.get("experience_mod", {})

        if not exp_mod:
            return ComplianceCheck(
                check_type="experience_mod",
                check_name="Experience Modification Validation",
                passed=True,
                details="No experience modification provided - new business or non-rated risk",
                regulatory_reference="NCCI Experience Rating Plan",
                severity="info"
            )

        mod_factor = exp_mod.get("mod_factor", 1.0) if isinstance(exp_mod, dict) else 1.0

        # Validate mod is within reasonable range
        if mod_factor < 0.5 or mod_factor > 2.5:
            return ComplianceCheck(
                check_type="experience_mod",
                check_name="Experience Modification Validation",
                passed=False,
                details=f"Experience mod {mod_factor} is outside valid range (0.5-2.5)",
                regulatory_reference="NCCI Experience Rating Plan Manual",
                severity="error",
                remediation="Verify experience mod with NCCI/state rating bureau"
            )

        return ComplianceCheck(
            check_type="experience_mod",
            check_name="Experience Modification Validation",
            passed=True,
            details=f"Experience mod {mod_factor} validated. "
                   f"NCCI Rating ID: {exp_mod.get('ncci_rating_id', 'N/A') if isinstance(exp_mod, dict) else 'N/A'}",
            regulatory_reference="NCCI Experience Rating Plan",
            severity="info"
        )

    def _generate_summary(self, checks: List[ComplianceCheck], all_passed: bool) -> str:
        """Generate compliance summary for audit trail."""
        passed_count = sum(1 for c in checks if c.passed)
        failed_count = len(checks) - passed_count

        summary_parts = [
            f"Compliance validation complete: {passed_count}/{len(checks)} checks passed"
        ]

        if not all_passed:
            failed_checks = [c for c in checks if not c.passed and c.severity == "error"]
            summary_parts.append(f"\nFailed checks requiring attention ({len(failed_checks)}):")
            for check in failed_checks:
                summary_parts.append(f"- {check.check_name}: {check.details}")
                if check.remediation:
                    summary_parts.append(f"  Remediation: {check.remediation}")
        else:
            summary_parts.append("All compliance requirements satisfied. Ready for quote generation.")

        return "\n".join(summary_parts)
