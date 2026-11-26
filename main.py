from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, List, Optional


class ServiceCategory(str, Enum):
    CONSULTATION = "Consultation"
    DIAGNOSTIC = "Diagnostic"
    TREATMENT = "Treatment"


class PatientClassification(str, Enum):
    EMERGENCY_PRIORITY = "Emergency Priority"
    INSURED_CASHLESS = "Insured / Cashless"
    INSURED_COPAY = "Insured / Co-Pay"
    SUBSIDIZED_WELFARE = "Subsidized / Welfare"
    CONCESSIONAL_SELF_PAY = "Concessional Self-Pay"
    STANDARD_SELF_PAY = "Standard Self-Pay"


class BillingValidationError(ValueError):
    """Raised when a patient record or charge violates hospital billing constraints."""


@dataclass(frozen=True)
class PaymentPolicy:
    """Configurable hospital billing rules, concession rates, and validation constraints."""
    daily_ward_rate: float = 2500.0
    emergency_surcharge_pct: float = 15.0
    max_single_invoice_limit: float = 1_000_000.0

    # Conditional concession percentages
    senior_citizen_age: int = 60
    senior_citizen_discount_pct: float = 15.0
    pediatric_age_limit: int = 12
    pediatric_diagnostic_discount_pct: float = 10.0
    welfare_income_ceiling: float = 250_000.0
    welfare_subsidy_pct: float = 40.0
    follow_up_consultation_discount_pct: float = 50.0

    # Policy rules
    allow_concession_stacking: bool = False  # If False, highest eligible concession wins
    cashless_min_coverage_pct: float = 90.0  # Threshold separating Cashless vs Co-Pay


@dataclass
class ChargeItem:
    """Represents a single billable clinical service."""
    code: str
    description: str
    category: ServiceCategory
    unit_cost: float
    quantity: int = 1
    is_follow_up: bool = False

    @property
    def subtotal(self) -> float:
        return round(self.unit_cost * self.quantity, 2)


@dataclass
class PatientBillingInput:
    """Patient demographic, clinical stay, insurance, and itemized service data."""
    patient_id: str
    name: str
    age: int
    annual_household_income: float
    is_emergency: bool = False
    emergency_auth_code: Optional[str] = None
    days_admitted: int = 0
    has_insurance: bool = False
    insurance_coverage_pct: float = 0.0
    insurance_max_claim_limit: float = 0.0
    services: List[ChargeItem] = field(default_factory=list)


@dataclass
class HospitalInvoice:
    """Validated, itemized final invoice with classification and concession breakdown."""
    patient_id: str
    patient_name: str
    classification: PatientClassification
    category_totals: Dict[str, float]
    ward_charges: float
    emergency_surcharge: float
    gross_bill: float
    applied_concessions: List[str]
    total_concession_amount: float
    net_billable_amount: float
    insurance_approved_amount: float
    patient_payable_amount: float


class HospitalBillingEngine:
    """Validates constraints, computes charges & concessions, and classifies patients."""

    def __init__(self, policy: Optional[PaymentPolicy] = None):
        self.policy = policy or PaymentPolicy()

    def validate_billing_constraints(self, patient: PatientBillingInput) -> None:
        """Enforces strict data integrity and hospital policy constraints before billing."""
        errors: List[str] = []

        if not patient.patient_id.strip() or not patient.name.strip():
            errors.append("Patient ID and name must be non-empty.")

        if not (0 <= patient.age <= 130):
            errors.append(f"Invalid patient age: {patient.age}.")

        if patient.annual_household_income < 0:
            errors.append("Annual household income cannot be negative.")

        if patient.days_admitted < 0:
            errors.append("Days admitted cannot be negative.")

        if patient.is_emergency and not (patient.emergency_auth_code and patient.emergency_auth_code.strip()):
            errors.append("Emergency admission requires a valid emergency_auth_code.")

        if patient.has_insurance:
            if not (0.0 < patient.insurance_coverage_pct <= 100.0):
                errors.append(
                    f"Insurance coverage ({patient.insurance_coverage_pct}%) must be in (0, 100]."
                )
            if patient.insurance_max_claim_limit <= 0:
                errors.append("Insured patients must have a positive insurance_max_claim_limit.")
        elif patient.insurance_coverage_pct > 0:
            errors.append("insurance_coverage_pct cannot be set when has_insurance is False.")

        if not patient.services and patient.days_admitted == 0:
            errors.append("Invoice must contain at least one service or inpatient stay day.")

        for item in patient.services:
            if item.unit_cost < 0:
                errors.append(f"Service '{item.code}' has negative unit_cost ({item.unit_cost}).")
            if item.quantity <= 0:
                errors.append(f"Service '{item.code}' must have quantity >= 1.")
            if item.is_follow_up and item.category != ServiceCategory.CONSULTATION:
                errors.append(
                    f"Service '{item.code}': is_follow_up applies only to Consultation items."
                )

        if errors:
            raise BillingValidationError(" | ".join(errors))

    def classify_patient(self, patient: PatientBillingInput) -> PatientClassification:
        """Classifies a patient strictly according to the active PaymentPolicy."""
        if patient.is_emergency:
            return PatientClassification.EMERGENCY_PRIORITY

        if patient.has_insurance:
            if patient.insurance_coverage_pct >= self.policy.cashless_min_coverage_pct:
                return PatientClassification.INSURED_CASHLESS
            return PatientClassification.INSURED_COPAY

        if patient.annual_household_income <= self.policy.welfare_income_ceiling:
            return PatientClassification.SUBSIDIZED_WELFARE

        has_demographic_concession = (
            patient.age >= self.policy.senior_citizen_age
            or patient.age <= self.policy.pediatric_age_limit
        )
        if has_demographic_concession:
            return PatientClassification.CONCESSIONAL_SELF_PAY

        return PatientClassification.STANDARD_SELF_PAY

    def _calculate_concessions(
        self,
        patient: PatientBillingInput,
        category_totals: Dict[str, float],
        follow_up_consultation_total: float,
        gross_bill: float,
    ) -> tuple[float, List[str]]:
        """Computes eligible conditional concessions based on policy stacking rules."""
        # Insurance-billed accounts do not receive self-pay demographic/welfare discounts
        if patient.has_insurance:
            return 0.0, []

        candidates: List[tuple[str, float]] = []

        # 1. Low-income / Welfare subsidy (applies to gross bill)
        if patient.annual_household_income <= self.policy.welfare_income_ceiling:
            amt = gross_bill * (self.policy.welfare_subsidy_pct / 100.0)
            candidates.append(
                (f"Welfare Subsidy ({self.policy.welfare_subsidy_pct:.0f}% on gross)", amt)
            )

        # 2. Senior citizen concession (applies to gross bill)
        if patient.age >= self.policy.senior_citizen_age:
            amt = gross_bill * (self.policy.senior_citizen_discount_pct / 100.0)
            candidates.append(
                (f"Senior Citizen ({self.policy.senior_citizen_discount_pct:.0f}% on gross)", amt)
            )

        # 3. Pediatric concession (applies specifically to Diagnostic charges)
        if patient.age <= self.policy.pediatric_age_limit and category_totals[ServiceCategory.DIAGNOSTIC.value] > 0:
            amt = category_totals[ServiceCategory.DIAGNOSTIC.value] * (
                self.policy.pediatric_diagnostic_discount_pct / 100.0
            )
            candidates.append(
                (
                    f"Pediatric Diagnostic ({self.policy.pediatric_diagnostic_discount_pct:.0f}% on diagnostics)",
                    amt,
                )
            )

        # 4. Follow-up consultation concession
        if follow_up_consultation_total > 0:
            amt = follow_up_consultation_total * (
                self.policy.follow_up_consultation_discount_pct / 100.0
            )
            candidates.append(
                (
                    f"Follow-Up Consult ({self.policy.follow_up_consultation_discount_pct:.0f}% on follow-up)",
                    amt,
                )
            )

        if not candidates:
            return 0.0, []

        if self.policy.allow_concession_stacking:
            total_discount = min(gross_bill, sum(amt for _, amt in candidates))
            labels = [label for label, _ in candidates]
            return round(total_discount, 2), labels

        # Non-stacking policy: pick the single highest-value concession
        best_label, best_amt = max(candidates, key=lambda x: x[1])
        return round(min(gross_bill, best_amt), 2), [best_label]

    def generate_invoice(self, patient: PatientBillingInput) -> HospitalInvoice:
        """Executes validation, charge aggregation, concessions, insurance split, and classification."""
        self.validate_billing_constraints(patient)
        classification = self.classify_patient(patient)

        category_totals = {
            ServiceCategory.CONSULTATION.value: 0.0,
            ServiceCategory.DIAGNOSTIC.value: 0.0,
            ServiceCategory.TREATMENT.value: 0.0,
        }
        follow_up_consultation_total = 0.0

        for item in patient.services:
            category_totals[item.category.value] += item.subtotal
            if item.category == ServiceCategory.CONSULTATION and item.is_follow_up:
                follow_up_consultation_total += item.subtotal

        ward_charges = patient.days_admitted * self.policy.daily_ward_rate
        base_subtotal = sum(category_totals.values()) + ward_charges

        emergency_surcharge = (
            base_subtotal * (self.policy.emergency_surcharge_pct / 100.0)
            if patient.is_emergency
            else 0.0
        )

        gross_bill = base_subtotal + emergency_surcharge

        if gross_bill > self.policy.max_single_invoice_limit:
            raise BillingValidationError(
                f"Gross bill ({gross_bill:,.2f}) exceeds single-invoice ceiling "
                f"({self.policy.max_single_invoice_limit:,.2f}); requires audit approval."
            )

        concession_amount, applied_concessions = self._calculate_concessions(
            patient=patient,
            category_totals=category_totals,
            follow_up_consultation_total=follow_up_consultation_total,
            gross_bill=gross_bill,
        )

        net_billable = max(0.0, gross_bill - concession_amount)

        insurance_approved = 0.0
        if patient.has_insurance:
            raw_claim = net_billable * (patient.insurance_coverage_pct / 100.0)
            insurance_approved = min(raw_claim, patient.insurance_max_claim_limit)

        patient_payable = max(0.0, net_billable - insurance_approved)

        return HospitalInvoice(
            patient_id=patient.patient_id,
            patient_name=patient.name,
            classification=classification,
            category_totals={k: round(v, 2) for k, v in category_totals.items()},
            ward_charges=round(ward_charges, 2),
            emergency_surcharge=round(emergency_surcharge, 2),
            gross_bill=round(gross_bill, 2),
            applied_concessions=applied_concessions,
            total_concession_amount=round(concession_amount, 2),
            net_billable_amount=round(net_billable, 2),
            insurance_approved_amount=round(insurance_approved, 2),
            patient_payable_amount=round(patient_payable, 2),
        )


# --- Example Execution ---
if __name__ == "__main__":
    policy = PaymentPolicy(allow_concession_stacking=False)
    engine = HospitalBillingEngine(policy)

    sample_patients = [
        # 1. Insured Cashless Inpatient
        PatientBillingInput(
            patient_id="P-1001",
            name="Ananya Menon",
            age=42,
            annual_household_income=950_000,
            days_admitted=2,
            has_insurance=True,
            insurance_coverage_pct=90.0,
            insurance_max_claim_limit=50_000.0,
            services=[
                ChargeItem("CON-10", "General Physician Consult", ServiceCategory.CONSULTATION, 800.0, 2),
                ChargeItem("DIA-22", "MRI Spine & CBC Panel", ServiceCategory.DIAGNOSTIC, 6500.0, 1),
                ChargeItem("TRT-45", "Physiotherapy & IV Analgesics", ServiceCategory.TREATMENT, 4200.0, 1),
            ],
        ),
        # 2. Senior Citizen + Welfare Eligible (Non-stacking picks higher 40% Welfare subsidy)
        PatientBillingInput(
            patient_id="P-1002",
            name="Raghavendra Rao",
            age=68,
            annual_household_income=180_000,
            days_admitted=0,
            has_insurance=False,
            services=[
                ChargeItem("CON-12", "Cardiology Follow-Up", ServiceCategory.CONSULTATION, 1000.0, 1, is_follow_up=True),
                ChargeItem("DIA-05", "Echocardiogram & Lipid Profile", ServiceCategory.DIAGNOSTIC, 2800.0, 1),
                ChargeItem("TRT-08", "Cardiac Medication Pack", ServiceCategory.TREATMENT, 1200.0, 1),
            ],
        ),
        # 3. Emergency Priority Patient
        PatientBillingInput(
            patient_id="P-1003",
            name="Karthik Subramanian",
            age=29,
            annual_household_income=600_000,
            is_emergency=True,
            emergency_auth_code="ER-2026-8841",
            days_admitted=1,
            has_insurance=True,
            insurance_coverage_pct=75.0,
            insurance_max_claim_limit=20_000.0,
            services=[
                ChargeItem("CON-99", "Emergency Trauma Consult", ServiceCategory.CONSULTATION, 1500.0, 1),
                ChargeItem("DIA-30", "CT Scan Head", ServiceCategory.DIAGNOSTIC, 4000.0, 1),
                ChargeItem("TRT-71", "Emergency Suturing & Stabilization", ServiceCategory.TREATMENT, 5500.0, 1),
            ],
        ),
    ]

    for p in sample_patients:
        inv = engine.generate_invoice(p)
        print(f"=== Invoice: {inv.patient_id} | {inv.patient_name} ===")
        print(f"Classification     : {inv.classification.value}")
        print(f"Service Totals     : {inv.category_totals}")
        print(f"Ward / ER Surcharge: {inv.ward_charges:.2f} / {inv.emergency_surcharge:.2f}")
        print(f"Gross Bill         : {inv.gross_bill:.2f}")
        print(f"Concessions        : -{inv.total_concession_amount:.2f} ({', '.join(inv.applied_concessions) or 'None'})")
        print(f"Insurance Approved : -{inv.insurance_approved_amount:.2f}")
        print(f"Patient Payable    : {inv.patient_payable_amount:.2f}\n")
