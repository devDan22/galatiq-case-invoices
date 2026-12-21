from __future__ import annotations
from pydantic import BaseModel
from typing import Optional, List


class LineItem(BaseModel):
    item: str
    quantity: float
    unit_price: Optional[float] = None


class InvoiceData(BaseModel):
    invoice_number: Optional[str] = None
    vendor: Optional[str] = None
    date: Optional[str] = None
    due_date: Optional[str] = None
    items: List[LineItem] = []
    total: Optional[float] = None
    tax_amount: Optional[float] = None
    shipping_amount: Optional[float] = None
    currency: str = "USD"
    source_file: Optional[str] = None
    raw_text: Optional[str] = None


class CheckResult(BaseModel):
    name: str
    passed: bool
    detail: Optional[str] = None


class ValidationResult(BaseModel):
    passed: bool
    flags: List[str] = []
    checks: List[CheckResult] = []


class ApprovalResult(BaseModel):
    approved: bool
    reasoning: str
    final_reasoning: str


class PaymentResult(BaseModel):
    status: str
    message: str


class ProcessingResult(BaseModel):
    invoice: InvoiceData
    validation: ValidationResult
    approval: Optional[ApprovalResult] = None
    payment: Optional[PaymentResult] = None
