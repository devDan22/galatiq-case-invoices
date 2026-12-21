"""
Ingestion agent — parses invoices (TXT, PDF, JSON, CSV, XML) and
extracts structured data, using Grok for messy/unstructured content.
"""
import csv
import json
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Optional

import llm
from models import InvoiceData, LineItem

_EXTRACT_TOOL = {
    "name": "extract_invoice",
    "description": "Extract structured invoice data from raw document text.",
    "input_schema": {
        "type": "object",
        "properties": {
            "invoice_number": {"type": "string"},
            "vendor":         {"type": "string"},
            "date":           {"type": "string", "description": "ISO date YYYY-MM-DD if determinable"},
            "due_date":       {"type": "string", "description": "ISO date YYYY-MM-DD if determinable"},
            "items": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "item":       {"type": "string"},
                        "quantity":   {"type": "number"},
                        "unit_price": {"type": "number"},
                    },
                    "required": ["item", "quantity"],
                },
            },
            "total":           {"type": "number"},
            "tax_amount":      {"type": "number", "description": "Total tax amount if explicitly stated, else omit"},
            "shipping_amount": {"type": "number", "description": "Shipping/freight amount if explicitly stated, else omit"},
            "currency":        {"type": "string", "description": "Three-letter currency code, default USD"},
        },
        "required": ["invoice_number", "vendor", "date", "due_date", "items", "total", "currency"],
    },
}


# ---------------------------------------------------------------------------
# File readers
# ---------------------------------------------------------------------------

def _read_file(invoice_path: str) -> str:
    path = Path(invoice_path)
    ext = path.suffix.lower()

    if ext == ".pdf":
        try:
            import pdfplumber
        except ImportError:
            raise RuntimeError("pdfplumber is required for PDF files: pip install pdfplumber")
        with pdfplumber.open(invoice_path) as pdf:
            return "\n".join(page.extract_text() or "" for page in pdf.pages)

    return path.read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# Structured parsers (avoid LLM call when format is clean)
# ---------------------------------------------------------------------------

def _parse_json(raw: str) -> Optional[InvoiceData]:
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return None

    vendor_field = data.get("vendor", {})
    vendor_name = vendor_field.get("name") if isinstance(vendor_field, dict) else vendor_field

    items = [
        LineItem(
            item=li.get("item", ""),
            quantity=float(li.get("quantity", 0)),
            unit_price=li.get("unit_price"),
        )
        for li in data.get("line_items", [])
    ]

    return InvoiceData(
        invoice_number=data.get("invoice_number"),
        vendor=vendor_name,
        date=data.get("date"),
        due_date=data.get("due_date"),
        items=items,
        total=data.get("total"),
        tax_amount=data.get("tax_amount"),
        shipping_amount=data.get("shipping_amount"),
        currency=data.get("currency", "USD"),
    )


def _parse_xml(raw: str) -> Optional[InvoiceData]:
    try:
        root = ET.fromstring(raw)
    except ET.ParseError:
        return None

    header = root.find("header") or root

    items = [
        LineItem(
            item=el.findtext("name") or "",
            quantity=float(el.findtext("quantity") or 0),
            unit_price=float(el.findtext("unit_price")) if el.findtext("unit_price") else None,
        )
        for el in root.findall(".//item")
    ]

    total_text        = root.findtext(".//total")
    tax_amount_text   = root.findtext(".//tax_amount")
    shipping_text     = root.findtext(".//shipping") or root.findtext(".//shipping_amount")
    return InvoiceData(
        invoice_number=header.findtext("invoice_number"),
        vendor=header.findtext("vendor"),
        date=header.findtext("date"),
        due_date=header.findtext("due_date"),
        items=items,
        total=float(total_text) if total_text else None,
        tax_amount=float(tax_amount_text) if tax_amount_text else None,
        shipping_amount=float(shipping_text) if shipping_text else None,
        currency=header.findtext("currency") or "USD",
    )


def _parse_csv(raw: str) -> Optional[InvoiceData]:
    try:
        reader = list(csv.DictReader(raw.splitlines()))
    except Exception:
        return None

    if not reader:
        return None

    first = reader[0]
    items: list[LineItem] = []
    total: Optional[float] = None
    tax_amount: Optional[float] = None
    shipping_amount: Optional[float] = None

    for row in reader:
        item_name  = row.get("Item", "").strip()
        qty_str    = row.get("Qty", "").strip()
        price_str  = row.get("Unit Price", "").strip()
        line_total = row.get("Line Total", "").strip()

        def _to_float(s: str) -> Optional[float]:
            try:
                return float(s.replace(",", "").replace("$", "").strip())
            except ValueError:
                return None

        # Summary rows (no item/qty, label in Unit Price column)
        if not item_name and not qty_str:
            if price_str == "Total:":
                total = _to_float(line_total)
            elif price_str.startswith("Tax"):
                tax_amount = _to_float(line_total)
            elif price_str.lower().startswith("ship") or price_str.lower().startswith("freight"):
                shipping_amount = _to_float(line_total)
            continue

        if not item_name or not qty_str:
            continue
        try:
            qty = float(qty_str)
        except ValueError:
            continue

        unit_price = _to_float(price_str) if price_str else None
        items.append(LineItem(item=item_name, quantity=qty, unit_price=unit_price))

    return InvoiceData(
        invoice_number=first.get("Invoice Number"),
        vendor=first.get("Vendor"),
        date=first.get("Date"),
        due_date=first.get("Due Date"),
        items=items,
        total=total,
        tax_amount=tax_amount,
        shipping_amount=shipping_amount,
        currency="USD",
    )


# ---------------------------------------------------------------------------
# LLM extraction fallback
# ---------------------------------------------------------------------------

def _extract_with_llm(raw_text: str) -> InvoiceData:
    prompt = (
        "Extract the invoice data from this document. "
        "Handle typos, non-standard date formats, and irregular formatting carefully.\n\n"
        f"{raw_text}"
    )
    d = llm.extract_with_tool(prompt, _EXTRACT_TOOL)

    items = [
        LineItem(
            item=i.get("item", ""),
            quantity=float(i.get("quantity", 0)),
            unit_price=i.get("unit_price"),
        )
        for i in d.get("items", [])
    ]
    return InvoiceData(
        invoice_number=d.get("invoice_number"),
        vendor=d.get("vendor"),
        date=d.get("date"),
        due_date=d.get("due_date"),
        items=items,
        total=d.get("total"),
        tax_amount=d.get("tax_amount"),
        shipping_amount=d.get("shipping_amount"),
        currency=d.get("currency", "USD"),
    )


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

def run(invoice_path: str) -> InvoiceData:
    raw = _read_file(invoice_path)
    ext = Path(invoice_path).suffix.lower()

    parsers = {
        ".json": _parse_json,
        ".xml":  _parse_xml,
        ".csv":  _parse_csv,
    }

    result: Optional[InvoiceData] = None
    if ext in parsers:
        result = parsers[ext](raw)

    # Fall back to LLM for TXT/PDF or when structured parse yields no items
    if result is None or not result.items:
        result = _extract_with_llm(raw)

    result.source_file = invoice_path
    result.raw_text = raw
    return result
