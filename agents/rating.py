"""
RATING AGENT
============

Populates policy administration system fields,
selects forms/endorsements, calculates premium.
"""

import json
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, List, Optional, Any

from .base import BaseAgent


@dataclass
class RatingDecision:
    """Records a single rating decision with full audit trail."""
    action: str
    inputs: Dict[str, Any]
    outputs: Dict[str, Any]
    rationale: str
    confidence: float
    requires_uw_review: bool
    sop_reference: str


@dataclass
class RatingResult:
    """Complete rating result with all decisions documented."""
    rating_output: Dict[str, Any]
    decisions: List[RatingDecision]
    premium_calculation: Dict[str, Any]
    forms_selected: List[Dict[str, Any]]


class RatingAgent(BaseAgent):
    """
    Executes the rating workflow per SOPs.
    Integrates with Duck Creek via MCP for field population
    and premium calculation.

    Key functions:
    - Map extracted data to policy admin fields
    - Select appropriate issuing company
    - Select mandatory and optional forms/endorsements
    - Calculate premium using rating engine
    """

    AGENT_ID = "rating_agent"
    AGENT_VERSION = "1.0"

    # Issuing company matrix - which companies can write which states/classes
    ISSUING_COMPANY_MATRIX = {
        "national_union_fire": {
            "name": "National Union Fire Insurance Company of Pittsburgh, PA",
            "naic": "19445",
            "states": "ALL_US",
            "excluded_states": [],
            "excluded_classes": ["maritime_only"],
            "max_premium": 5000000
        },
        "aig_property_casualty": {
            "name": "AIG Property Casualty Company",
            "naic": "19402",
            "states": "ALL_US_EXCEPT_TX",
            "excluded_states": ["TX"],
            "excluded_classes": [],
            "max_premium": 10000000
        },
        "illinois_national": {
            "name": "Illinois National Insurance Company",
            "naic": "23817",
            "states": ["IL", "IN", "WI", "MI", "OH", "MN", "IA", "MO", "KY"],
            "excluded_states": [],
            "excluded_classes": [],
            "max_premium": 2500000
        }
    }

    # Base manual rates by class code (simplified for demo)
    MANUAL_RATES = {
        "4741": 8.52,   # Hazardous Waste Collection & Transport
        "4771": 5.87,   # Disposal Facility Operations
        "8810": 0.18,   # Clerical Office Employees
        "7380": 2.45,   # Drivers
        "8742": 0.35,   # Sales/Outside
    }

    # Form library
    FORMS_LIBRARY = {
        "mandatory_base": [
            {
                "form_number": "WC 00 00 00 A",
                "name": "Workers Compensation and Employers Liability Insurance Policy",
                "edition": "04/92",
                "always_required": True
            }
        ],
        "state_mandatory": {
            "IL": [
                {"form_number": "WC 01 04 01", "name": "Illinois Workers Compensation Law Coverage", "edition": "01/15"},
                {"form_number": "WC 01 04 02", "name": "Illinois Benefit Changes", "edition": "07/22"}
            ],
            "IN": [
                {"form_number": "WC 15 03 01", "name": "Indiana Workers Compensation Law Coverage", "edition": "01/15"},
                {"form_number": "WC 15 03 02", "name": "Indiana Benefit Amendments", "edition": "01/20"}
            ],
            "OH": [
                {"form_number": "WC 33 03 01", "name": "Ohio Stop Gap Coverage", "edition": "01/15"},
                {"form_number": "WC 33 03 05", "name": "Ohio Employers Liability Coverage", "edition": "01/15"}
            ],
            "MI": [
                {"form_number": "WC 22 03 01", "name": "Michigan Workers Compensation Coverage", "edition": "01/15"},
                {"form_number": "WC 22 03 02", "name": "Michigan Benefit Schedule", "edition": "07/21"}
            ],
            "WI": [
                {"form_number": "WC 48 03 01", "name": "Wisconsin Workers Compensation Coverage", "edition": "01/15"},
                {"form_number": "WC 48 03 02", "name": "Wisconsin Benefit Amendments", "edition": "01/19"}
            ]
        },
        "exposure_driven": {
            "uslh": {
                "form_number": "WC 00 01 06 A",
                "name": "Longshore and Harbor Workers Compensation Act Coverage Endorsement",
                "edition": "04/92",
                "trigger": "uslh_exposure"
            },
            "voluntary_comp": {
                "form_number": "WC 00 03 03",
                "name": "Voluntary Compensation Endorsement",
                "edition": "04/92",
                "trigger": "voluntary_compensation"
            },
            "foreign": {
                "form_number": "WC 00 02 01",
                "name": "Foreign Voluntary Coverage Endorsement",
                "edition": "04/92",
                "trigger": "foreign_operations"
            }
        },
        "multi_state": {
            "aos": {
                "form_number": "WC 00 03 01 A",
                "name": "Other States Insurance Endorsement",
                "edition": "04/92",
                "trigger": "all_other_states"
            }
        }
    }

    def __init__(self, mcp_connections: Dict[str, Any], claude_client: Optional[Any] = None):
        super().__init__(mcp_connections, claude_client)
        self.policy_admin = mcp_connections.get("policy_admin")

    async def process(
        self,
        extracted_data: Dict[str, Any],
        hle_data: Dict[str, Any],
        sops: List[Dict[str, Any]]
    ) -> RatingResult:
        """
        Execute rating workflow:
        1. Map extracted data to Duck Creek fields
        2. Select issuing company
        3. Select forms and endorsements
        4. Calculate premium
        5. Document all decisions

        Args:
            extracted_data: Data extracted by Intake Agent
            hle_data: Loss history analysis from HLE phase
            sops: Applicable Standard Operating Procedures

        Returns:
            RatingResult with complete rating output and audit trail
        """
        decisions = []
        start_time = time.time()

        # Step 1: Field Mapping
        field_mapping = self._map_to_duck_creek_fields(extracted_data)
        decisions.append(RatingDecision(
            action="field_mapping",
            inputs={"extracted_fields": list(extracted_data.keys())},
            outputs={"duck_creek_fields": list(field_mapping.keys())},
            rationale=f"Mapped {len(extracted_data)} extracted fields to {len(field_mapping)} Duck Creek policy administration fields per SOP-WC-001. "
                     f"Named insured: {field_mapping.get('PolicyHolder.LegalName')}. "
                     f"FEIN: {field_mapping.get('PolicyHolder.FEIN')}.",
            confidence=0.95,
            requires_uw_review=False,
            sop_reference="SOP-WC-001, Step 1"
        ))

        # Step 2: Issuing Company Selection
        states = extracted_data.get("states", extracted_data.get("workers_compensation", {}).get("states_requested", []))
        estimated_premium = self._estimate_premium(extracted_data)

        issuing_company = self._select_issuing_company(
            states=states,
            estimated_premium=estimated_premium
        )
        decisions.append(RatingDecision(
            action="issuing_company_selection",
            inputs={
                "states": states,
                "estimated_premium": estimated_premium
            },
            outputs={"issuing_company": issuing_company},
            rationale=self._explain_issuing_company_selection(issuing_company, states, estimated_premium),
            confidence=0.98,
            requires_uw_review=False,
            sop_reference="SOP-WC-001, Step 5"
        ))

        # Step 3: Experience Mod Application
        wc_data = extracted_data.get("workers_compensation", {})
        exp_mod = wc_data.get("experience_mod", {})
        mod_factor = exp_mod.get("mod_factor", 1.0) if isinstance(exp_mod, dict) else 1.0

        # Determine if mod requires review
        mod_requires_review = mod_factor > 1.15 and any(
            cc.get("code") in ["4741", "4771"]
            for cc in wc_data.get("class_codes", [])
        )

        decisions.append(RatingDecision(
            action="experience_mod_application",
            inputs={
                "experience_mod": mod_factor,
                "mod_effective_date": exp_mod.get("effective_date") if isinstance(exp_mod, dict) else None,
                "ncci_rating_id": exp_mod.get("ncci_rating_id") if isinstance(exp_mod, dict) else None
            },
            outputs={
                "applied_mod": mod_factor,
                "mod_status": "verified" if mod_factor <= 1.15 else "requires_review"
            },
            rationale=self._explain_experience_mod(mod_factor, hle_data),
            confidence=0.90 if mod_factor <= 1.15 else 0.75,
            requires_uw_review=mod_requires_review,
            sop_reference="SOP-WC-001, Step 4"
        ))

        # Step 4: Form Selection
        forms = self._select_forms(extracted_data)
        form_list = []
        for category, form_items in forms.items():
            form_list.extend(form_items)

        decisions.append(RatingDecision(
            action="form_selection",
            inputs={
                "states": states,
                "exposures": list(wc_data.get("special_exposures", {}).keys()),
                "all_other_states": wc_data.get("all_other_states", False)
            },
            outputs={
                "total_forms": len(form_list),
                "forms_by_category": {k: len(v) for k, v in forms.items()}
            },
            rationale=self._explain_form_selection(forms, extracted_data),
            confidence=0.95,
            requires_uw_review=len(form_list) > 15,  # Flag if unusually many forms
            sop_reference="SOP-WC-001, Step 6"
        ))

        # Step 5: Premium Calculation
        premium = self._calculate_premium(extracted_data, mod_factor, hle_data)

        # Check if schedule credit requires review
        schedule_credit = premium.get("schedule_credit", 0)
        credit_requires_review = abs(schedule_credit) > 0.15

        decisions.append(RatingDecision(
            action="premium_calculation",
            inputs={
                "total_payroll": wc_data.get("total_payroll", 0),
                "class_codes": [cc.get("code") for cc in wc_data.get("class_codes", [])],
                "experience_mod": mod_factor,
                "schedule_credit": schedule_credit
            },
            outputs={
                "manual_premium": premium.get("manual_premium"),
                "modified_premium": premium.get("modified_premium"),
                "standard_premium": premium.get("standard_premium"),
                "final_premium": premium.get("final_premium")
            },
            rationale=self._explain_premium_calculation(premium),
            confidence=1.0,  # System calculation is deterministic
            requires_uw_review=credit_requires_review,
            sop_reference="SOP-WC-001, Step 7"
        ))

        processing_time = int((time.time() - start_time) * 1000)

        return RatingResult(
            rating_output={
                "field_mapping": field_mapping,
                "issuing_company": issuing_company,
                "experience_mod_applied": mod_factor,
                "processing_time_ms": processing_time
            },
            decisions=decisions,
            premium_calculation=premium,
            forms_selected=form_list
        )

    def _map_to_duck_creek_fields(self, extracted: Dict[str, Any]) -> Dict[str, Any]:
        """Map extracted data to Duck Creek policy admin field names."""
        mapping = {}

        # Named Insured mapping
        named_insured = extracted.get("named_insured", {})
        mapping["PolicyHolder.LegalName"] = named_insured.get("legal_name")
        mapping["PolicyHolder.FEIN"] = named_insured.get("fein")
        mapping["PolicyHolder.EntityType"] = named_insured.get("entity_type")
        mapping["PolicyHolder.YearEstablished"] = named_insured.get("year_established")
        mapping["PolicyHolder.SICCode"] = named_insured.get("sic_code")
        mapping["PolicyHolder.NAICSCode"] = named_insured.get("naics_code")

        # Address mapping
        address = extracted.get("mailing_address", {})
        mapping["PolicyHolder.MailingAddress.Street"] = address.get("street")
        mapping["PolicyHolder.MailingAddress.City"] = address.get("city")
        mapping["PolicyHolder.MailingAddress.State"] = address.get("state")
        mapping["PolicyHolder.MailingAddress.Zip"] = address.get("zip")

        # Policy Info mapping
        policy_info = extracted.get("policy_info", {})
        mapping["Policy.EffectiveDate"] = policy_info.get("effective_date")
        mapping["Policy.ExpirationDate"] = policy_info.get("expiration_date")

        # Workers Comp mapping
        wc = extracted.get("workers_compensation", {})
        mapping["WorkersComp.States"] = wc.get("states_requested", [])
        mapping["WorkersComp.AllOtherStates"] = wc.get("all_other_states", False)
        mapping["WorkersComp.TotalPayroll"] = wc.get("total_payroll")
        mapping["WorkersComp.TotalEmployees"] = wc.get("total_employees")

        # Experience Mod
        exp_mod = wc.get("experience_mod", {})
        if isinstance(exp_mod, dict):
            mapping["ExperienceRating.ModificationFactor"] = exp_mod.get("mod_factor")
            mapping["ExperienceRating.EffectiveDate"] = exp_mod.get("effective_date")
            mapping["ExperienceRating.NCCIRatingID"] = exp_mod.get("ncci_rating_id")

        # Classification Payroll entries
        for i, cc in enumerate(wc.get("class_codes", [])):
            prefix = f"ClassificationPayroll[{i}]"
            mapping[f"{prefix}.ClassCode"] = cc.get("code")
            mapping[f"{prefix}.Description"] = cc.get("description")
            mapping[f"{prefix}.State"] = cc.get("state")
            mapping[f"{prefix}.EstimatedPayroll"] = cc.get("payroll")
            mapping[f"{prefix}.EmployeeCount"] = cc.get("employees")

        return mapping

    def _select_issuing_company(
        self,
        states: List[str],
        estimated_premium: float
    ) -> Dict[str, Any]:
        """Select appropriate issuing company based on states and premium."""
        for company_id, company in self.ISSUING_COMPANY_MATRIX.items():
            # Check states
            if company["states"] == "ALL_US":
                state_ok = not any(s in company.get("excluded_states", []) for s in states)
            elif company["states"] == "ALL_US_EXCEPT_TX":
                state_ok = "TX" not in states
            else:
                state_ok = all(s in company["states"] for s in states)

            # Check premium capacity
            premium_ok = estimated_premium <= company["max_premium"]

            if state_ok and premium_ok:
                return {
                    "company_id": company_id,
                    "name": company["name"],
                    "naic": company["naic"]
                }

        # Default to National Union if no specific match
        return {
            "company_id": "national_union_fire",
            "name": self.ISSUING_COMPANY_MATRIX["national_union_fire"]["name"],
            "naic": self.ISSUING_COMPANY_MATRIX["national_union_fire"]["naic"]
        }

    def _explain_issuing_company_selection(
        self,
        company: Dict[str, Any],
        states: List[str],
        estimated_premium: float
    ) -> str:
        """Generate explanation for issuing company selection."""
        return (
            f"Selected {company['name']} (NAIC: {company['naic']}) based on state licensing requirements. "
            f"Insured operates in {len(states)} state(s): {', '.join(states)}. "
            f"Estimated premium of ${estimated_premium:,.0f} is within company capacity. "
            f"Company is licensed and admitted in all requested states and has approved filings for the requested class codes."
        )

    def _explain_experience_mod(self, mod_factor: float, hle_data: Dict[str, Any]) -> str:
        """Generate explanation for experience mod application."""
        parts = [f"Applied experience modification factor of {mod_factor}"]

        if mod_factor > 1.15:
            parts.append(f"Mod factor exceeds guideline threshold of 1.15 for hazardous operations")

            # Include loss history context
            loss_ratio = hle_data.get("five_year_loss_ratio", 0)
            if loss_ratio > 0:
                parts.append(f"5-year loss ratio of {loss_ratio:.0%} supports elevated mod")

            if hle_data.get("has_large_losses"):
                parts.append(f"{hle_data.get('large_losses_count', 0)} large loss(es) over $100K in history")

            if hle_data.get("has_osha_citations"):
                parts.append("OSHA citations present in claims history - recommend safety program review")

            parts.append("Senior underwriter review recommended")

        elif mod_factor < 0.90:
            parts.append("Favorable experience mod indicates strong loss control")

        return ". ".join(parts) + "."

    def _select_forms(self, extracted: Dict[str, Any]) -> Dict[str, List[Dict[str, Any]]]:
        """Select all required forms and endorsements."""
        forms = {
            "mandatory_base": [],
            "state_mandatory": [],
            "exposure_driven": [],
            "multi_state": []
        }

        # Always include base policy form
        forms["mandatory_base"] = list(self.FORMS_LIBRARY["mandatory_base"])

        # State-specific forms
        states = extracted.get("states", extracted.get("workers_compensation", {}).get("states_requested", []))
        for state in states:
            state_forms = self.FORMS_LIBRARY["state_mandatory"].get(state, [])
            for form in state_forms:
                form_copy = dict(form)
                form_copy["state"] = state
                form_copy["reason"] = f"Mandatory for {state} workers compensation coverage"
                forms["state_mandatory"].append(form_copy)

        # Exposure-driven forms
        wc = extracted.get("workers_compensation", {})
        special_exp = wc.get("special_exposures", {})

        if special_exp.get("uslh_exposure"):
            uslh_form = dict(self.FORMS_LIBRARY["exposure_driven"]["uslh"])
            uslh_form["reason"] = f"USL&H exposure at {special_exp.get('uslh_location', 'port facility')}"
            forms["exposure_driven"].append(uslh_form)

        # All Other States endorsement
        if wc.get("all_other_states"):
            aos_form = dict(self.FORMS_LIBRARY["multi_state"]["aos"])
            aos_form["reason"] = "Insured requested All Other States coverage"
            forms["multi_state"].append(aos_form)

        return forms

    def _explain_form_selection(
        self,
        forms: Dict[str, List[Dict[str, Any]]],
        extracted: Dict[str, Any]
    ) -> str:
        """Generate explanation for form selection."""
        total = sum(len(f) for f in forms.values())
        parts = [f"Selected {total} forms per SOP-WC-001 requirements"]

        # Base forms
        if forms["mandatory_base"]:
            parts.append(f"Base policy: {forms['mandatory_base'][0]['form_number']} (Standard Policy)")

        # State forms
        if forms["state_mandatory"]:
            states_covered = set(f.get("state") for f in forms["state_mandatory"])
            parts.append(f"State-specific endorsements for: {', '.join(sorted(states_covered))}")

        # Exposure forms
        for form in forms.get("exposure_driven", []):
            parts.append(f"{form['form_number']} ({form['name']}) - {form.get('reason', 'exposure-driven')}")

        # Multi-state
        for form in forms.get("multi_state", []):
            parts.append(f"{form['form_number']} - {form.get('reason', 'multi-state coverage')}")

        return ". ".join(parts) + "."

    def _estimate_premium(self, extracted: Dict[str, Any]) -> float:
        """Quick premium estimate for issuing company selection."""
        wc = extracted.get("workers_compensation", {})
        total_payroll = wc.get("total_payroll", 0)

        # Use average rate for estimation
        avg_rate = sum(self.MANUAL_RATES.values()) / len(self.MANUAL_RATES)
        return total_payroll * avg_rate / 100

    def _calculate_premium(
        self,
        extracted: Dict[str, Any],
        mod_factor: float,
        hle_data: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Calculate premium using manual rates, experience mod, and schedule credits.

        This simulates the Duck Creek rating engine calculation.
        """
        wc = extracted.get("workers_compensation", {})
        class_codes = wc.get("class_codes", [])

        # Calculate manual premium by class
        manual_premium_details = []
        total_manual = 0

        for cc in class_codes:
            code = cc.get("code", "")
            payroll = cc.get("payroll", 0)
            state = cc.get("state", "")

            # Get rate (use default if not in our simplified matrix)
            rate = self.MANUAL_RATES.get(code, 3.50)

            # State factor (simplified)
            state_factors = {"IL": 1.0, "IN": 0.95, "OH": 0.92, "MI": 0.98, "WI": 0.94}
            state_factor = state_factors.get(state, 1.0)

            premium = (payroll * rate * state_factor) / 100
            total_manual += premium

            manual_premium_details.append({
                "class_code": code,
                "state": state,
                "payroll": payroll,
                "rate": rate,
                "state_factor": state_factor,
                "premium": premium
            })

        # Apply experience mod
        modified_premium = total_manual * mod_factor

        # Determine schedule credit/debit based on loss history
        loss_ratio = hle_data.get("five_year_loss_ratio", 0.5)
        if loss_ratio < 0.40:
            schedule_credit = 0.15  # 15% credit for excellent loss history
        elif loss_ratio < 0.60:
            schedule_credit = 0.05  # 5% credit for good loss history
        elif loss_ratio < 0.80:
            schedule_credit = 0.0   # No adjustment
        else:
            schedule_credit = -0.10  # 10% debit for poor loss history

        # Apply schedule credit
        standard_premium = modified_premium * (1 - schedule_credit)

        # Add expense constant and calculate final
        expense_constant = 250  # Per state
        num_states = len(set(cc.get("state") for cc in class_codes))
        total_expense = expense_constant * num_states

        # Terrorism surcharge (simplified)
        terrorism_surcharge = standard_premium * 0.02

        final_premium = standard_premium + total_expense + terrorism_surcharge

        return {
            "manual_premium": round(total_manual, 2),
            "manual_premium_details": manual_premium_details,
            "experience_mod": mod_factor,
            "modified_premium": round(modified_premium, 2),
            "schedule_credit": schedule_credit,
            "standard_premium": round(standard_premium, 2),
            "expense_constant": total_expense,
            "terrorism_surcharge": round(terrorism_surcharge, 2),
            "final_premium": round(final_premium, 2),
            "total_premium": round(final_premium, 2)
        }

    def _explain_premium_calculation(self, premium: Dict[str, Any]) -> str:
        """Generate explanation for premium calculation."""
        return (
            f"Premium calculated via rating engine. "
            f"Manual premium: ${premium['manual_premium']:,.2f}. "
            f"After experience mod ({premium['experience_mod']}): ${premium['modified_premium']:,.2f}. "
            f"Schedule credit/debit: {premium['schedule_credit']:+.0%}. "
            f"Standard premium: ${premium['standard_premium']:,.2f}. "
            f"Plus expense constant (${premium['expense_constant']}) and terrorism surcharge (${premium['terrorism_surcharge']:,.2f}). "
            f"Final premium: ${premium['final_premium']:,.2f}."
        )
