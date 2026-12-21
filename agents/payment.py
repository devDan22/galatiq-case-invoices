"""
Payment agent — calls mock payment API or logs rejection with reasoning.
Records outcome in the processed_invoices table for duplicate detection.
"""
import sqlite3
from datetime import datetime

from models import ApprovalResult, InvoiceData, PaymentResult
from setup_db import DB_PATH


def _mock_payment(vendor: str, amount: float) -> dict:
    print(f"Paid ${amount:,.2f} to {vendor}")
    return {"status": "success"}


def _record(invoice_number: "str | None", status: str) -> None:
    if not invoice_number:
        return
    conn = sqlite3.connect(DB_PATH)
    conn.execute(
        "INSERT OR REPLACE INTO processed_invoices VALUES (?, ?, ?)",
        (invoice_number, datetime.utcnow().isoformat(), status),
    )
    conn.commit()
    conn.close()


def run(invoice: InvoiceData, approval: ApprovalResult) -> PaymentResult:
    if not approval.approved:
        _record(invoice.invoice_number, "rejected")
        return PaymentResult(
            status="rejected",
            message=f"Payment withheld. Reason: {approval.final_reasoning}",
        )

    result = _mock_payment(
        vendor=invoice.vendor or "Unknown Vendor",
        amount=invoice.total or 0.0,
    )

    status = result.get("status", "unknown")
    _record(invoice.invoice_number, status)

    total_str = f"${invoice.total:,.2f}" if invoice.total is not None else "unknown amount"
    return PaymentResult(
        status=status,
        message=f"Payment of {total_str} to {invoice.vendor} processed successfully.",
    )
