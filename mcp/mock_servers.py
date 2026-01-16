"""
Mock MCP Servers
================

Mock implementations of MCP servers for demonstration.
In production, these would connect to actual enterprise systems.
"""

import json
import random
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Any


class MockPolicyAdminMCP:
    """
    Mock Duck Creek Policy Administration MCP Server.

    Simulates:
    - Policy data read/write
    - Premium calculation
    - Form selection validation
    """

    def __init__(self):
        self.name = "Duck Creek MCP"
        self.description = "Policy administration system integration"
        self.capabilities = ["read_policy", "write_rating_data", "calculate_premium", "select_forms"]

    async def read_policy(self, policy_number: str) -> Dict[str, Any]:
        """Read existing policy data."""
        return {
            "policy_number": policy_number,
            "status": "not_found",
            "message": "Policy number not in mock database"
        }

    async def write_rating_data(self, submission_id: str, data: Dict[str, Any]) -> Dict[str, Any]:
        """Write rating data to policy admin system."""
        return {
            "status": "success",
            "submission_id": submission_id,
            "transaction_id": f"TX-{datetime.now().strftime('%Y%m%d%H%M%S')}-{random.randint(1000, 9999)}",
            "fields_written": len(data),
            "timestamp": datetime.utcnow().isoformat()
        }

    async def calculate_premium(
        self,
        field_data: Dict[str, Any],
        forms: List[Dict[str, Any]]
    ) -> Dict[str, Any]:
        """
        Calculate premium using Duck Creek rating engine.

        In production, this would call the actual rating engine.
        For demo, returns a simulated calculation.
        """
        # Simulate rating engine response
        base_premium = random.uniform(800000, 2500000)

        return {
            "calculation_id": f"CALC-{random.randint(10000, 99999)}",
            "status": "success",
            "manual_premium": base_premium,
            "modified_premium": base_premium * 1.24,  # Apply mod
            "standard_premium": base_premium * 1.24 * 0.95,  # Apply credit
            "final_premium": base_premium * 1.24 * 0.95 + 1250,  # Add expenses
            "total": base_premium * 1.24 * 0.95 + 1250,
            "currency": "USD",
            "rating_timestamp": datetime.utcnow().isoformat()
        }

    async def validate_forms(self, forms: List[str], state: str) -> Dict[str, Any]:
        """Validate form selection against filed forms library."""
        return {
            "status": "valid",
            "forms_validated": len(forms),
            "state": state,
            "all_forms_filed": True,
            "validation_timestamp": datetime.utcnow().isoformat()
        }


class MockDocumentStoreMCP:
    """
    Mock SharePoint/Document Store MCP Server.

    Simulates:
    - SOP retrieval
    - Underwriting guidelines access
    - Submission document storage
    """

    def __init__(self, data_path: Optional[Path] = None):
        self.name = "SharePoint/GDW MCP"
        self.description = "Access to SOPs, guidelines, broker submissions"
        self.capabilities = ["read_document", "search_documents", "get_loss_runs"]
        self.data_path = data_path or Path(__file__).parent.parent / "data"

    async def get_applicable_sops(
        self,
        line_of_business: str,
        state: str
    ) -> List[Dict[str, Any]]:
        """Retrieve applicable SOPs for the given LOB and state."""
        sop_path = self.data_path / "sops" / "sop_wc_001.json"

        if sop_path.exists():
            with open(sop_path) as f:
                sop = json.load(f)

            # Check if SOP applies to this state
            applicable_states = sop.get("applicable_states", [])
            if state in applicable_states or not applicable_states:
                return [sop]

        return []

    async def search_documents(
        self,
        query: str,
        document_type: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """Search documents by query."""
        return [
            {
                "document_id": "DOC-001",
                "title": f"Search results for: {query}",
                "type": document_type or "general",
                "relevance_score": 0.85
            }
        ]

    async def get_loss_runs(self, insured_fein: str) -> Dict[str, Any]:
        """Retrieve loss runs for an insured."""
        loss_runs_path = self.data_path / "loss_runs.json"

        if loss_runs_path.exists():
            with open(loss_runs_path) as f:
                return json.load(f)

        return {"status": "not_found", "fein": insured_fein}

    async def store_document(
        self,
        document: Dict[str, Any],
        folder: str
    ) -> Dict[str, Any]:
        """Store a document in the document management system."""
        return {
            "status": "success",
            "document_id": f"DOC-{datetime.now().strftime('%Y%m%d%H%M%S')}",
            "folder": folder,
            "stored_at": datetime.utcnow().isoformat()
        }


class MockComplianceMCP:
    """
    Mock Regulatory/Compliance MCP Server.

    Simulates:
    - State filing requirement lookups
    - Form library validation
    - Regulatory logging
    """

    def __init__(self):
        self.name = "Regulatory MCP"
        self.description = "State filing requirements, form libraries"
        self.capabilities = ["validate_forms", "check_state_requirements", "log_decision"]
        self.decision_log: List[Dict[str, Any]] = []

    async def check_state_requirements(self, state: str) -> Dict[str, Any]:
        """Get state-specific regulatory requirements."""
        requirements = {
            "IL": {
                "state": "IL",
                "regulator": "Illinois Department of Insurance",
                "rate_filing_required": True,
                "form_filing_required": True,
                "surplus_lines_threshold": 25000,
                "special_requirements": ["Workers compensation certificates required for all employers"]
            },
            "IN": {
                "state": "IN",
                "regulator": "Indiana Department of Insurance",
                "rate_filing_required": True,
                "form_filing_required": True,
                "surplus_lines_threshold": 25000,
                "special_requirements": []
            },
            "OH": {
                "state": "OH",
                "regulator": "Ohio Bureau of Workers Compensation",
                "monopolistic": True,
                "rate_filing_required": False,
                "form_filing_required": True,
                "special_requirements": ["Stop Gap coverage only - state fund for WC"]
            },
            "MI": {
                "state": "MI",
                "regulator": "Michigan DIFS",
                "rate_filing_required": True,
                "form_filing_required": True,
                "surplus_lines_threshold": 25000,
                "special_requirements": []
            },
            "WI": {
                "state": "WI",
                "regulator": "Wisconsin OCI",
                "rate_filing_required": True,
                "form_filing_required": True,
                "surplus_lines_threshold": 25000,
                "special_requirements": []
            }
        }

        return requirements.get(state, {
            "state": state,
            "regulator": f"{state} Department of Insurance",
            "rate_filing_required": True,
            "form_filing_required": True,
            "special_requirements": []
        })

    async def validate_forms(
        self,
        forms: List[str],
        state: str
    ) -> Dict[str, Any]:
        """Validate forms against state filing requirements."""
        # In production, would check actual filing database
        return {
            "status": "valid",
            "state": state,
            "forms_checked": len(forms),
            "all_filed": True,
            "validation_timestamp": datetime.utcnow().isoformat()
        }

    async def log_decision(
        self,
        decision: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Log an AI decision for regulatory audit trail."""
        log_entry = {
            "log_id": f"LOG-{len(self.decision_log) + 1:06d}",
            "logged_at": datetime.utcnow().isoformat(),
            **decision
        }
        self.decision_log.append(log_entry)

        return {
            "status": "logged",
            "log_id": log_entry["log_id"]
        }

    def get_decision_log(self) -> List[Dict[str, Any]]:
        """Retrieve all logged decisions."""
        return self.decision_log


class MockBrokerCommsMCP:
    """
    Mock Outlook/Email MCP Server.

    Simulates:
    - Reading broker emails
    - Drafting responses
    - Parsing intent from correspondence
    """

    def __init__(self):
        self.name = "Outlook/Email MCP"
        self.description = "Broker correspondence and endorsement requests"
        self.capabilities = ["read_email", "draft_response", "parse_intent"]
        self.outbox: List[Dict[str, Any]] = []

    async def read_email(self, message_id: str) -> Dict[str, Any]:
        """Read an email message."""
        return {
            "message_id": message_id,
            "status": "not_found",
            "message": "Email not in mock inbox"
        }

    async def draft_response(
        self,
        to: str,
        subject: str,
        body: str,
        in_reply_to: Optional[str] = None
    ) -> Dict[str, Any]:
        """Draft an email response."""
        draft = {
            "draft_id": f"DRAFT-{datetime.now().strftime('%Y%m%d%H%M%S')}",
            "to": to,
            "subject": subject,
            "body": body,
            "in_reply_to": in_reply_to,
            "created_at": datetime.utcnow().isoformat(),
            "status": "draft"
        }
        self.outbox.append(draft)

        return {
            "status": "draft_created",
            "draft_id": draft["draft_id"]
        }

    async def parse_intent(self, email_content: str) -> Dict[str, Any]:
        """Parse the intent from email content."""
        content_lower = email_content.lower()

        intents = []
        if "new business" in content_lower or "submission" in content_lower:
            intents.append("new_business_submission")
        if "endorsement" in content_lower or "change" in content_lower:
            intents.append("endorsement_request")
        if "renewal" in content_lower:
            intents.append("renewal_request")
        if "claim" in content_lower or "loss" in content_lower:
            intents.append("claim_inquiry")
        if "quote" in content_lower:
            intents.append("quote_request")

        return {
            "detected_intents": intents or ["general_inquiry"],
            "confidence": 0.85 if intents else 0.50,
            "analysis_timestamp": datetime.utcnow().isoformat()
        }


class MockMCPConnections:
    """
    Factory for creating mock MCP connections.

    Provides a dictionary-like interface matching what the agents expect.
    """

    def __init__(self, data_path: Optional[Path] = None):
        self._connections = {
            "policy_admin": MockPolicyAdminMCP(),
            "document_store": MockDocumentStoreMCP(data_path),
            "compliance": MockComplianceMCP(),
            "broker_comms": MockBrokerCommsMCP(),
        }

    def get(self, key: str, default: Any = None) -> Any:
        """Get an MCP connection by key."""
        return self._connections.get(key, default)

    def __getitem__(self, key: str) -> Any:
        """Dictionary-style access to connections."""
        return self._connections[key]

    def __contains__(self, key: str) -> bool:
        """Check if connection exists."""
        return key in self._connections

    def keys(self):
        """Return connection keys."""
        return self._connections.keys()

    def items(self):
        """Return connection items."""
        return self._connections.items()
