"""
INTAKE AGENT
============

Processes unstructured broker submissions and extracts
structured data for downstream rating.
"""

import json
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, List, Optional, Any

from .base import BaseAgent


@dataclass
class ExtractedField:
    """Represents a single extracted field with metadata."""
    value: Any
    source_text: str
    reasoning: str
    confidence: float
    ambiguous: bool = False
    alternatives: List[Any] = field(default_factory=list)


@dataclass
class ExtractionResult:
    """Complete result of document extraction."""
    document_type: str  # "submission", "loss_run", "endorsement_request"
    extracted_data: Dict[str, Any]
    extraction_rationale: str
    confidence: float
    missing_fields: List[str]
    ambiguous_fields: List[Dict[str, Any]]
    processing_time_ms: int


class IntakeAgent(BaseAgent):
    """
    Parses broker submissions in various formats (PDF, email, Excel)
    and extracts structured policy data.

    Uses Claude for intelligent document understanding with
    chain-of-thought reasoning for audit trail compliance.
    """

    AGENT_ID = "intake_agent"
    AGENT_VERSION = "1.0"

    REQUIRED_FIELDS = {
        "WC": [
            "named_insured.legal_name",
            "named_insured.fein",
            "named_insured.entity_type",
            "policy_info.effective_date",
            "policy_info.expiration_date",
            "workers_compensation.states_requested",
            "workers_compensation.class_codes",
            "workers_compensation.total_payroll",
            "workers_compensation.experience_mod"
        ],
        "GL": [
            "named_insured.legal_name",
            "named_insured.fein",
            "policy_info.effective_date",
            "policy_info.expiration_date",
            "operations.description",
            "operations.annual_revenue",
            "general_liability.limits_requested"
        ]
    }

    def __init__(self, mcp_connections: Dict[str, Any], claude_client: Optional[Any] = None):
        super().__init__(mcp_connections, claude_client)

    async def process(self, raw_submission: Dict[str, Any]) -> ExtractionResult:
        """
        Main extraction pipeline:
        1. Identify document type
        2. Extract structured fields
        3. Validate completeness
        4. Flag ambiguities for human review

        Args:
            raw_submission: Raw broker submission data

        Returns:
            ExtractionResult with extracted fields and confidence scores
        """
        start_time = time.time()

        # Step 1: Document Classification
        doc_type = self._classify_document(raw_submission)

        # Step 2: Extract fields based on document type
        # For demo, use pre-extracted data if available, otherwise simulate extraction
        if "extracted_application_data" in raw_submission:
            extracted = self._process_pre_extracted_data(raw_submission["extracted_application_data"])
        else:
            extracted = await self._extract_fields_with_llm(raw_submission, doc_type)

        # Step 3: Determine lines of business
        lobs = self._determine_lines_of_business(extracted)
        extracted["lines_of_business"] = lobs

        # Step 4: Completeness Check
        missing = self._check_completeness(extracted, lobs)

        # Step 5: Find ambiguities
        ambiguous = self._find_ambiguities(extracted)

        # Step 6: Confidence Scoring
        confidence = self._calculate_confidence(extracted, missing, ambiguous)

        # Step 7: Build Rationale for Audit
        rationale = self._build_extraction_rationale(extracted, missing, ambiguous)

        processing_time = int((time.time() - start_time) * 1000)

        return ExtractionResult(
            document_type=doc_type,
            extracted_data=extracted,
            extraction_rationale=rationale,
            confidence=confidence,
            missing_fields=missing,
            ambiguous_fields=ambiguous,
            processing_time_ms=processing_time
        )

    def _classify_document(self, raw: Dict[str, Any]) -> str:
        """Classify the document type based on content analysis."""
        email_content = raw.get("email_content", {})
        subject = email_content.get("subject", "").lower()
        body = email_content.get("body", "").lower()

        if "new business" in subject or "submission" in subject:
            return "new_business_submission"
        elif "endorsement" in subject or "change" in subject:
            return "endorsement_request"
        elif "renewal" in subject:
            return "renewal_submission"
        elif "loss run" in subject or "loss run" in body:
            return "loss_runs"

        # Default based on attachments
        attachments = raw.get("attachments", [])
        for att in attachments:
            if "acord" in att.get("filename", "").lower():
                return "new_business_submission"
            if "loss" in att.get("filename", "").lower():
                return "loss_runs"

        return "new_business_submission"

    def _process_pre_extracted_data(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Process pre-extracted application data (simulating what
        would come from document OCR/parsing).
        """
        extracted = {}

        # Named Insured
        if "named_insured" in data:
            extracted["named_insured"] = {
                "legal_name": data["named_insured"].get("legal_name"),
                "dba": data["named_insured"].get("dba"),
                "fein": data["named_insured"].get("fein"),
                "entity_type": data["named_insured"].get("entity_type"),
                "year_established": data["named_insured"].get("year_established"),
                "sic_code": data["named_insured"].get("sic_code"),
                "naics_code": data["named_insured"].get("naics_code"),
            }

        # Mailing Address
        if "mailing_address" in data:
            extracted["mailing_address"] = data["mailing_address"]
            # Set primary state from mailing address
            extracted["primary_state"] = data["mailing_address"].get("state")

        # Policy Info
        if "policy_info" in data:
            extracted["policy_info"] = data["policy_info"]

        # Operations
        if "operations" in data:
            extracted["operations"] = data["operations"]

        # Workers Compensation
        if "workers_compensation" in data:
            wc = data["workers_compensation"]
            extracted["workers_compensation"] = {
                "states_requested": wc.get("states_requested", []),
                "all_other_states": wc.get("all_other_states", False),
                "class_codes": wc.get("class_codes", []),
                "total_payroll": wc.get("total_payroll", 0),
                "total_employees": wc.get("total_employees", 0),
                "experience_mod": wc.get("experience_mod", {}),
                "special_exposures": wc.get("special_exposures", {})
            }
            # Extract states for easy access
            extracted["states"] = wc.get("states_requested", [])

        # General Liability
        if "general_liability" in data:
            extracted["general_liability"] = data["general_liability"]

        # Prior Coverage
        if "prior_coverage" in data:
            extracted["prior_coverage"] = data["prior_coverage"]

        return extracted

    async def _extract_fields_with_llm(
        self,
        raw: Dict[str, Any],
        doc_type: str
    ) -> Dict[str, Any]:
        """
        Use Claude to extract fields with explicit reasoning.

        Key technique: Ask Claude to think step-by-step and
        express uncertainty for audit trail.
        """
        # Build content string from submission
        content_parts = []

        email = raw.get("email_content", {})
        if email:
            content_parts.append(f"Subject: {email.get('subject', '')}")
            content_parts.append(f"Body:\n{email.get('body', '')}")

        content = "\n\n".join(content_parts)

        # Determine required fields based on likely LOB
        required_fields = []
        if "wc" in content.lower() or "workers" in content.lower():
            required_fields.extend(self.REQUIRED_FIELDS.get("WC", []))
        if "gl" in content.lower() or "general liability" in content.lower():
            required_fields.extend(self.REQUIRED_FIELDS.get("GL", []))

        extraction_prompt = f"""
You are extracting data from a commercial insurance submission.
Document type: {doc_type}

For each field you extract:
1. State the exact text you found
2. Explain why you believe this is the correct value
3. Rate your confidence (0.0-1.0)
4. Flag if the value is ambiguous or could have multiple interpretations

REQUIRED FIELDS: {required_fields}

DOCUMENT CONTENT:
{content}

Respond in JSON format with this structure:
{{
    "named_insured": {{
        "legal_name": {{
            "value": "<extracted value>",
            "source_text": "<exact text from document>",
            "reasoning": "<why this is correct>",
            "confidence": 0.95,
            "ambiguous": false
        }},
        ...
    }},
    ...
}}
"""

        if self.claude:
            response = await self.call_claude(
                extraction_prompt,
                system_prompt="You are an expert insurance document processor. Extract data accurately and express uncertainty when appropriate."
            )
            try:
                return json.loads(response)
            except json.JSONDecodeError:
                pass

        # Demo fallback - return minimal extraction from email
        return self._extract_from_email(raw)

    def _extract_from_email(self, raw: Dict[str, Any]) -> Dict[str, Any]:
        """Fallback extraction from email content for demo."""
        email = raw.get("email_content", {})
        body = email.get("body", "")

        extracted = {
            "named_insured": {},
            "policy_info": {},
            "operations": {},
            "states": []
        }

        # Simple pattern matching for demo
        lines = body.split("\n")
        for line in lines:
            line_lower = line.lower().strip()
            if "named insured:" in line_lower:
                extracted["named_insured"]["legal_name"] = line.split(":")[-1].strip()
            elif "fein:" in line_lower:
                extracted["named_insured"]["fein"] = line.split(":")[-1].strip()
            elif "effective:" in line_lower or "effective date:" in line_lower:
                extracted["policy_info"]["effective_date"] = line.split(":")[-1].strip()
            elif "states:" in line_lower:
                states_str = line.split(":")[-1].strip()
                extracted["states"] = [s.strip() for s in states_str.split(",")]

        return extracted

    def _determine_lines_of_business(self, extracted: Dict[str, Any]) -> List[str]:
        """Determine which lines of business are being requested."""
        lobs = []

        if "workers_compensation" in extracted:
            lobs.append("WC")

        if "general_liability" in extracted:
            lobs.append("GL")

        # Check policy info for LOBs
        policy_info = extracted.get("policy_info", {})
        if isinstance(policy_info.get("lines_of_business"), list):
            for lob in policy_info["lines_of_business"]:
                if lob not in lobs:
                    lobs.append(lob)

        return lobs if lobs else ["WC"]  # Default to WC

    def _check_completeness(
        self,
        extracted: Dict[str, Any],
        lobs: List[str]
    ) -> List[str]:
        """Check for missing required fields."""
        missing = []

        for lob in lobs:
            required = self.REQUIRED_FIELDS.get(lob, [])
            for field_path in required:
                if not self._get_nested_value(extracted, field_path):
                    missing.append(field_path)

        return missing

    def _get_nested_value(self, data: Dict, path: str) -> Any:
        """Get a value from nested dict using dot notation."""
        keys = path.split(".")
        value = data
        for key in keys:
            if isinstance(value, dict):
                value = value.get(key)
            else:
                return None
        return value

    def _find_ambiguities(self, extracted: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Find fields that may have ambiguous values."""
        ambiguous = []

        # Check for common ambiguities
        named_insured = extracted.get("named_insured", {})

        # DBA vs Legal Name ambiguity
        if named_insured.get("dba") and named_insured.get("legal_name"):
            if named_insured["dba"] != named_insured["legal_name"]:
                # Not actually ambiguous, but flag for awareness
                pass

        # Experience mod validation
        wc = extracted.get("workers_compensation", {})
        exp_mod = wc.get("experience_mod", {})
        if isinstance(exp_mod, dict):
            mod_factor = exp_mod.get("mod_factor", 1.0)
            if mod_factor > 1.5:
                ambiguous.append({
                    "field": "workers_compensation.experience_mod",
                    "value": mod_factor,
                    "reason": f"Experience mod {mod_factor} is unusually high. Verify with NCCI.",
                    "recommended_action": "Confirm mod factor with official NCCI records"
                })

        # USL&H exposure is noted but not flagged as ambiguous - it's clearly identified
        # and handled automatically by form selection in the rating phase.
        # The special exposure is documented in the extraction rationale for audit purposes.

        return ambiguous

    def _calculate_confidence(
        self,
        extracted: Dict[str, Any],
        missing: List[str],
        ambiguous: List[Dict[str, Any]]
    ) -> float:
        """
        Calculate overall extraction confidence.

        Factors:
        - Completeness of required fields
        - Number of ambiguous fields
        - Data consistency checks
        """
        base_confidence = 0.95

        # Deduct for missing fields
        if missing:
            missing_penalty = min(len(missing) * 0.05, 0.25)
            base_confidence -= missing_penalty

        # Deduct for ambiguities
        if ambiguous:
            ambiguity_penalty = min(len(ambiguous) * 0.03, 0.15)
            base_confidence -= ambiguity_penalty

        # Bonus for having key identifying info
        named_insured = extracted.get("named_insured", {})
        if named_insured.get("legal_name") and named_insured.get("fein"):
            base_confidence = min(base_confidence + 0.02, 0.98)

        return max(base_confidence, 0.50)

    def _build_extraction_rationale(
        self,
        extracted: Dict[str, Any],
        missing: List[str],
        ambiguous: List[Dict[str, Any]]
    ) -> str:
        """
        Build human-readable rationale for audit trail.

        This is critical for regulatory compliance - regulators
        need to understand WHY the AI made each decision.
        """
        rationale_parts = []

        # Named insured extraction
        named_insured = extracted.get("named_insured", {})
        if named_insured.get("legal_name"):
            rationale_parts.append(
                f"Identified named insured as '{named_insured['legal_name']}' "
                f"with FEIN {named_insured.get('fein', 'not provided')}"
            )

        # Policy info
        policy_info = extracted.get("policy_info", {})
        if policy_info.get("effective_date"):
            rationale_parts.append(
                f"Policy effective date: {policy_info['effective_date']} to {policy_info.get('expiration_date', 'not specified')}"
            )

        # Workers comp specifics
        wc = extracted.get("workers_compensation", {})
        if wc:
            states = wc.get("states_requested", extracted.get("states", []))
            rationale_parts.append(
                f"Workers Compensation coverage requested for {len(states)} state(s): {', '.join(states)}"
            )

            total_payroll = wc.get("total_payroll", 0)
            if total_payroll:
                rationale_parts.append(f"Total estimated payroll: ${total_payroll:,.0f}")

            exp_mod = wc.get("experience_mod", {})
            if isinstance(exp_mod, dict) and exp_mod.get("mod_factor"):
                rationale_parts.append(f"Experience modification factor: {exp_mod['mod_factor']}")

            # Special exposures
            special = wc.get("special_exposures", {})
            if special.get("uslh_exposure"):
                rationale_parts.append(
                    f"USL&H (Longshore) exposure identified at {special.get('uslh_location', 'unspecified location')}"
                )

        # Missing fields
        if missing:
            rationale_parts.append(f"Missing required fields: {', '.join(missing)}")

        # Ambiguities
        if ambiguous:
            for amb in ambiguous:
                rationale_parts.append(f"Ambiguity flagged: {amb['reason']}")

        return " | ".join(rationale_parts)
