"""
Galatiq Invoice Processing System
Usage: python main.py --invoice_path=data/invoices/invoice_1001.txt
"""
import argparse
import sys
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Galatiq multi-agent invoice processing system",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python main.py --invoice_path=data/invoices/invoice_1001.txt
  python main.py --invoice_path=data/invoices/invoice_1004.json
  python main.py --invoice_path=data/invoices/invoice_1007.csv
  python main.py --invoice_path=data/invoices/invoice_1014.xml
  python main.py --invoice_path=data/invoices/invoice_1011.pdf
  python main.py --setup_db   (re-initialise inventory database)
        """,
    )
    parser.add_argument(
        "--invoice_path",
        help="Path to invoice file (.txt, .pdf, .json, .csv, .xml)",
    )
    parser.add_argument(
        "--setup_db",
        action="store_true",
        help="Initialise (or reset) the inventory database and exit",
    )
    args = parser.parse_args()

    # Always auto-create the DB if it doesn't exist
    db_missing = not Path("inventory.db").exists()
    if args.setup_db or db_missing:
        from setup_db import setup_database
        setup_database()
        if args.setup_db:
            print("Inventory database initialised.")
            sys.exit(0)

    if not args.invoice_path:
        parser.error("--invoice_path is required")

    invoice_path = args.invoice_path
    if not Path(invoice_path).exists():
        print(f"Error: file not found: {invoice_path}", file=sys.stderr)
        sys.exit(1)

    from orchestrator import run
    result = run(invoice_path)

    if result.payment and result.payment.status not in ("success",):
        sys.exit(2)


if __name__ == "__main__":
    main()
