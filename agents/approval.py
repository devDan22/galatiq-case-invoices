"""
Approval agent — VP-level review with a 3-step reflection loop:
  1. Initial assessment
  2. Devil's advocate critique
  3. Final structured decision (tool use)
"""
import llm
from models import ApprovalResult, InvoiceData, ValidationResult

HIGH_VALUE_THRESHOLD = 10_000.0

_DECISION_TOOL = {
    "name": "approval_decision",
    "description": "Record the final approval or rejection decision for the invoice.",
    "input_schema": {
        "type": "object",
        "properties": {
            "approved": {
                "type": "boolean",
                "description": "True to approve, False to reject.",
            },
            "reasoning": {
                "type": "string",
                "description": "Concise final rationale (2-4 sentences).",
            },
        },
        "required": ["approved", "reasoning"],
    },
}

_STANDARD_PRICES = {
    "WidgetA": 250.00,
    "WidgetB": 500.00,
    "GadgetX": 750.00,
}
_PRICE_DEVIATION_THRESHOLD = 0.15  # 15%

_SYSTEM = (
    "You are a VP of Finance at Acme Corp reviewing invoices for approval. "
    "Your validation team has already checked inventory, stock levels, and fraud signals — trust those results. "
    "If validation passed, approve the invoice unless there is a concrete, specific reason not to. "
    "Do NOT reject based on soft concerns such as: date formatting, generic item descriptions, "
    "absence of supporting documentation, vendor credibility opinions, or non-standard tax rates. "
    "ONLY reject if: (1) validation failed, (2) there is clear evidence of fraud, "
    "(3) a line item is priced more than 15% above or below the standard price without an explicit "
    "reason stated on the invoice (e.g. 'volume discount', 'rush order', 'promotional price'). "
    "Invoices over $10,000 warrant a closer look but should still be approved if validation passed."
)


def _price_note(item_name: str, unit_price: float) -> str:
    """Return a deviation warning if unit_price strays >15% from standard."""
    key = item_name.replace(" ", "").split("(")[0]  # strip spaces + qualifiers
    std = _STANDARD_PRICES.get(key)
    if std is None or unit_price is None:
        return ""
    deviation = (unit_price - std) / std
    if abs(deviation) > _PRICE_DEVIATION_THRESHOLD:
        direction = "above" if deviation > 0 else "below"
        return f"  ⚠ {abs(deviation):.0%} {direction} standard (${std:,.2f})"
    return ""


def _summarise(invoice: InvoiceData, validation: ValidationResult) -> str:
    items_lines = "\n".join(
        f"  • {i.item}  qty={i.quantity:.0f}"
        + (f"  @ ${i.unit_price:,.2f}  = ${i.quantity * i.unit_price:,.2f}" if i.unit_price else "")
        + (_price_note(i.item, i.unit_price) if i.unit_price else "")
        for i in invoice.items
    )

    # Build cost breakdown so the VP can verify the total
    subtotal = sum(i.quantity * i.unit_price for i in invoice.items if i.unit_price is not None)
    breakdown_lines = f"  Subtotal: ${subtotal:,.2f}"
    if invoice.tax_amount is not None:
        breakdown_lines += f"\n  Tax:      ${invoice.tax_amount:,.2f}"
    if invoice.shipping_amount is not None:
        breakdown_lines += f"\n  Shipping: ${invoice.shipping_amount:,.2f}"
    expected = subtotal + (invoice.tax_amount or 0) + (invoice.shipping_amount or 0)
    breakdown_lines += f"\n  Expected: ${expected:,.2f}"
    if invoice.total is not None:
        match = "✓ matches" if abs(invoice.total - expected) <= 0.01 else "✗ MISMATCH"
        breakdown_lines += f"\n  Invoiced: ${invoice.total:,.2f}  ({match})"

    flags_lines = (
        "\n".join(f"  ⚠ {f}" for f in validation.flags)
        if validation.flags
        else "  None"
    )
    currency = invoice.currency or "USD"
    return (
        f"Invoice:    {invoice.invoice_number or 'N/A'}\n"
        f"Vendor:     {invoice.vendor or 'N/A'}\n"
        f"Date:       {invoice.date or 'N/A'}   Due: {invoice.due_date or 'N/A'}\n"
        f"Currency:   {currency}\n"
        f"Items:\n{items_lines}\n"
        f"Cost breakdown:\n{breakdown_lines}\n"
        f"Validation: {'PASSED' if validation.passed else 'FAILED'}\n"
        f"Flags:\n{flags_lines}"
    )


def run(invoice: InvoiceData, validation: ValidationResult) -> ApprovalResult:
    context = _summarise(invoice, validation)
    is_high_value = (invoice.total or 0.0) >= HIGH_VALUE_THRESHOLD

    high_value_note = (
        "\n⚠️  HIGH VALUE INVOICE — additional scrutiny required." if is_high_value else ""
    )

    # --- Step 1: Reasoning ---
    reasoning = llm.chat(
        model=llm.SMART_MODEL,
        system=_SYSTEM,
        max_tokens=400,
        messages=[{
            "role": "user",
            "content": (
                f"Review this invoice and explain your assessment.{high_value_note}\n\n"
                f"{context}\n\n"
                "If validation passed, the default is approval — "
                "only flag concrete issues, not stylistic or subjective concerns."
            ),
        }],
    )

    # --- Step 2: Final structured decision ---
    result = llm.chat_with_tool(
        model=llm.SMART_MODEL,
        system=_SYSTEM,
        tool=_DECISION_TOOL,
        max_tokens=200,
        messages=[
            {"role": "user",      "content": f"Review this invoice:{high_value_note}\n\n{context}"},
            {"role": "assistant", "content": reasoning},
            {"role": "user",      "content": "Make your final approve/reject decision."},
        ],
    )

    return ApprovalResult(
        approved=result["approved"],
        reasoning=reasoning,
        final_reasoning=result["reasoning"],
    )
