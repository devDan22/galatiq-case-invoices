"""
Validation agent — checks extracted invoice data against the inventory
database and applies fraud-signal heuristics.
"""
import re
import sqlite3
from collections import defaultdict
from datetime import datetime

from models import CheckResult, InvoiceData, ValidationResult
from setup_db import DB_PATH

_FRAUD_SIGNALS = [
    "urgent", "pay immediately", "wire transfer preferred",
    "avoid penalt", "yesterday", "immediate payment", "!!!",
]

_DATE_FORMATS = [
    "%Y-%m-%d",
    "%m/%d/%Y",
    "%d/%m/%Y",
    "%d-%m-%Y",
    "%m-%d-%Y",
    "%Y/%m/%d",
    "%B %d, %Y",
    "%b %d, %Y",
    "%d %B %Y",
    "%d %b %Y",
    "%d-%b-%Y",
    "%d-%b-%y",
]


def _normalize_item(name: str) -> str:
    name = re.sub(r'\s*\([^)]*\)', '', name)
    return name.replace(' ', '').strip()


def _parse_date(text: str):
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(text.strip(), fmt)
        except ValueError:
            continue
    return None


def run(invoice: InvoiceData) -> ValidationResult:
    flags = []
    checks = []

    def ok(name: str, detail: str = None):
        checks.append(CheckResult(name=name, passed=True, detail=detail))

    def fail(name: str, detail: str):
        checks.append(CheckResult(name=name, passed=False, detail=detail))
        flags.append(detail)

    # ── 1. Vendor present ────────────────────────────────────────────────────
    if invoice.vendor:
        ok("Vendor name present")
    else:
        fail("Vendor name present", "Missing vendor name")

    # ── 2. Invoice number present ────────────────────────────────────────────
    if invoice.invoice_number:
        ok("Invoice number present")
    else:
        fail("Invoice number present", "Missing invoice number")

    # ── 3. Due date valid ────────────────────────────────────────────────────
    if not invoice.due_date:
        fail("Due date present and valid", "Missing due date")
    elif _parse_date(invoice.due_date) is None:
        fail("Due date present and valid", f"Unparseable due date: '{invoice.due_date}'")
    else:
        ok("Due date present and valid")

    # ── 4. Non-negative total ────────────────────────────────────────────────
    if invoice.total is not None and invoice.total < 0:
        fail("Total is non-negative", f"Negative total: ${invoice.total:,.2f}")
    else:
        ok("Total is non-negative")

    # ── 5. Line items present ────────────────────────────────────────────────
    if invoice.items:
        ok("Line items present")
    else:
        fail("Line items present", "No line items found")

    # ── 6. All quantities valid ──────────────────────────────────────────────
    bad_qty = [i for i in invoice.items if i.quantity <= 0]
    if bad_qty:
        detail = "; ".join(f"'{i.item}': {i.quantity}" for i in bad_qty)
        fail("All quantities valid", f"Invalid quantities — {detail}")
    else:
        ok("All quantities valid")

    # ── 7. Total matches line-item calculation ───────────────────────────────
    if invoice.total is not None and invoice.items and all(i.unit_price is not None for i in invoice.items):
        calculated = sum(i.quantity * i.unit_price for i in invoice.items)
        expected = calculated
        breakdown = f"items ${calculated:,.2f}"
        if invoice.tax_amount is not None:
            expected += invoice.tax_amount
            breakdown += f" + tax ${invoice.tax_amount:,.2f}"
        if invoice.shipping_amount is not None:
            expected += invoice.shipping_amount
            breakdown += f" + shipping ${invoice.shipping_amount:,.2f}"
        if abs(invoice.total - expected) > 0.01:
            fail("Total matches line-item calculation",
                 f"Total ${invoice.total:,.2f} does not match {breakdown} = ${expected:,.2f}")
        else:
            ok("Total matches line-item calculation")
    else:
        ok("Total matches line-item calculation", "Skipped — missing unit prices")

    # ── 8. No fraud signals ──────────────────────────────────────────────────
    raw_lower = (invoice.raw_text or "").lower()
    hits = [s for s in _FRAUD_SIGNALS if s in raw_lower]
    if hits:
        fail("No fraud signals", f"Fraud signals detected: {', '.join(hits)}")
    else:
        ok("No fraud signals")

    # ── Database checks ──────────────────────────────────────────────────────
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()

    # Aggregate quantities by normalised item name
    totals = defaultdict(float)
    display = {}
    for item in invoice.items:
        if item.quantity <= 0:
            continue
        key = _normalize_item(item.item)
        totals[key] += item.quantity
        display.setdefault(key, item.item)

    # ── 10. All items in inventory ───────────────────────────────────────────
    unknown = []
    for key in totals:
        c.execute("SELECT stock FROM inventory WHERE REPLACE(item, ' ', '') = ?", (key,))
        if c.fetchone() is None:
            unknown.append(display[key])
    if unknown:
        fail("All items found in inventory", f"Unknown items: {', '.join(unknown)}")
    else:
        ok("All items found in inventory")

    # ── 11. No items out of stock ────────────────────────────────────────────
    out_of_stock = []
    over_stock = []
    for key, combined_qty in totals.items():
        c.execute("SELECT stock FROM inventory WHERE REPLACE(item, ' ', '') = ?", (key,))
        row = c.fetchone()
        if row is None:
            continue  # already flagged above
        stock = row[0]
        if stock == 0:
            out_of_stock.append(display[key])
        elif combined_qty > stock:
            over_stock.append(f"'{display[key]}' needs {combined_qty:.0f}, have {stock}")

    stock_issues = (
        ([f"Out of stock: {', '.join(out_of_stock)}"] if out_of_stock else []) +
        over_stock
    )
    if stock_issues:
        fail("Quantities within available stock", "; ".join(stock_issues))
    else:
        ok("Quantities within available stock")

    # ── 12. Vendor is trusted ────────────────────────────────────────────────
    if invoice.vendor:
        c.execute("SELECT trusted, notes FROM vendors WHERE name = ?", (invoice.vendor,))
        row = c.fetchone()
        if row is not None and not row[0]:
            notes = row[1] or ""
            fail("Vendor is trusted", f"Untrusted vendor: '{invoice.vendor}'" + (f" — {notes}" if notes else ""))
        else:
            ok("Vendor is trusted")
    else:
        ok("Vendor is trusted", "Skipped — no vendor name")

    conn.close()

    return ValidationResult(passed=len(flags) == 0, flags=flags, checks=checks)
