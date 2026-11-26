# Hospital-Billing-and-Patient-Classification
# Hospital Billing and Patient Classification System

A policy-driven hospital billing engine implemented in Python. It validates clinical and financial constraints, aggregates **Consultation**, **Diagnostic**, and **Treatment** charges, evaluates conditional concessions, splits insured claims, and classifies patients according to a supplied `PaymentPolicy`.

---

## Core Capabilities

1. **Departmental Charge Aggregation:** Groups and totals line items across `Consultation`, `Diagnostic`, and `Treatment` categories alongside inpatient daily ward charges and emergency triage surcharges.
2. **Pre-Billing Constraint Validation:** Blocks malformed or policy-violating records via `BillingValidationError` before invoice generation.
3. **Policy-Based Patient Classification:** Assigns each patient to a deterministic billing tier using a prioritized rule hierarchy.
4. **Conditional Concessions Engine:** Supports **Welfare/Low-Income**, **Senior Citizen**, **Pediatric Diagnostic**, and **Follow-Up Consultation** discounts with configurable stacking (`allow_concession_stacking=True/False`).

---

## Patient Classification Rules (Priority Order)

Patients are classified top-down against the supplied `PaymentPolicy`:

| Priority | Classification | Condition |
| :--- | :--- | :--- |
| **1** | `Emergency Priority` | `is_emergency == True` (requires `emergency_auth_code`; adds surcharge) |
| **2** | `Insured / Cashless` | `has_insurance == True` and `insurance_coverage_pct >= cashless_min_coverage_pct` |
| **3** | `Insured / Co-Pay` | `has_insurance == True` and `insurance_coverage_pct < cashless_min_coverage_pct` |
| **4** | `Subsidized / Welfare` | Uninsured and `annual_household_income <= welfare_income_ceiling` |
| **5** | `Concessional Self-Pay` | Uninsured and qualifies for Senior (`age >= 60`) or Pediatric (`age <= 12`) concession |
| **6** | `Standard Self-Pay` | Default self-pay classification |

---

## Validated Billing Constraints

`validate_billing_constraints()` enforces the following invariants:
- Non-empty patient ID and name; valid age range (`0–130`).
- Non-negative household income, admission days, and service unit costs.
- Positive service quantities (`quantity >= 1`) and non-empty billable items.
- `is_follow_up=True` allowed **only** on `Consultation` line items.
- Emergency visits must supply a non-empty `emergency_auth_code`.
- Insured patients must declare `insurance_coverage_pct` in `(0, 100]` and a positive `insurance_max_claim_limit`.
- Gross invoice total cannot exceed `policy.max_single_invoice_limit`.

---

## Project Structure

```text
├── hospital_billing.py   # Policy config, constraint validator, classifier, billing engine & demo
└── README.md             # System documentation
