"""
Session-scoped fixtures shared across the test suite.

Ingestion hits the LLM API, so each file is processed exactly once per
pytest session and the result is cached for all tests that need it.
"""
import pytest
from pathlib import Path

INVOICE_DIR = Path("data/invoices")


@pytest.fixture(scope="session", autouse=True)
def db():
    """Ensure the inventory database exists before any test runs."""
    from setup_db import setup_database
    setup_database()


@pytest.fixture(scope="session")
def ingested(db):
    """
    Run ingestion for every invoice file once and return a dict:
        { filename: InvoiceData | Exception }
    Failures are stored as the exception so tests can decide to skip or fail.
    """
    from agents.ingestion import run

    results = {}
    for path in sorted(INVOICE_DIR.glob("invoice_*")):
        try:
            results[path.name] = run(str(path))
        except Exception as exc:
            results[path.name] = exc
    return results
