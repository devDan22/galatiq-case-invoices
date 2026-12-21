"""
Run the full pipeline (ingestion → validation → approval → payment) for every
file in data/invoices/ and flag validation/approval mismatches.

Usage:
    source venv/bin/activate
    export GROK_API_KEY=xai-...
    python tests/test_ingestion_validation.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from rich import box
from rich.console import Console
from rich.table import Table

from setup_db import setup_database
import agents.ingestion  as ingestion_agent
import agents.validation as validation_agent
import agents.approval   as approval_agent
import agents.payment    as payment_agent

INVOICE_DIR = Path("data/invoices")
console = Console()


def process(path: Path):
    console.rule(f"[bold]{path.name}[/bold]")

    # ── Ingestion ─────────────────────────────────────────────────────────────
    try:
        invoice = ingestion_agent.run(str(path))
    except Exception as exc:
        console.print(f"  [red]INGESTION ERROR:[/red] {exc}")
        return None

    console.print(f"  [cyan]Vendor:[/cyan]    {invoice.vendor or '—'}")
    console.print(f"  [cyan]Invoice #:[/cyan] {invoice.invoice_number or '—'}")
    console.print(f"  [cyan]Due Date:[/cyan]  {invoice.due_date or '—'}")
    total_str = f"${invoice.total:,.2f}" if invoice.total is not None else "—"
    console.print(f"  [cyan]Total:[/cyan]     {total_str}")
    for item in invoice.items:
        price = f" @ ${item.unit_price:,.2f}" if item.unit_price else ""
        console.print(f"    • {item.item}  ×{item.quantity:.0f}{price}")

    # ── Validation ────────────────────────────────────────────────────────────
    try:
        validation = validation_agent.run(invoice)
    except Exception as exc:
        console.print(f"  [red]VALIDATION ERROR:[/red] {exc}")
        return None

    status = "[green]PASSED ✓[/green]" if validation.passed else "[red]FAILED ✗[/red]"
    console.print(f"  [bold]Validation:[/bold] {status}")
    for check in validation.checks:
        if check.passed:
            icon = "[green]☑[/green]"
            line = f"    {icon}  {check.name}"
            if check.detail:
                line += f" [dim]({check.detail})[/dim]"
        else:
            icon = "[red]☒[/red]"
            line = f"    {icon}  {check.name}"
            if check.detail:
                line += f" [red]— {check.detail}[/red]"
        console.print(line)

    # ── Approval ──────────────────────────────────────────────────────────────
    if not validation.passed:
        from models import ApprovalResult
        console.print("  [dim]Approval:   skipped (validation failed)[/dim]")
        approval = ApprovalResult(
            approved=False,
            reasoning="Skipped — invoice failed validation.",
            final_reasoning=f"Auto-rejected: validation flagged {len(validation.flags)} issue(s).",
        )
    else:
        try:
            approval = approval_agent.run(invoice, validation)
        except Exception as exc:
            console.print(f"  [red]APPROVAL ERROR:[/red] {exc}")
            return None

    if approval.approved:
        console.print("  [green]Approval:   APPROVED ✓[/green]")
    else:
        console.print("  [red]Approval:   REJECTED ✗[/red]")
    console.print(f"  [dim]Reason: {approval.final_reasoning}[/dim]")

    # ── Payment ───────────────────────────────────────────────────────────────
    try:
        payment = payment_agent.run(invoice, approval)
    except Exception as exc:
        console.print(f"  [red]PAYMENT ERROR:[/red] {exc}")
        return None

    pay_color = "green" if payment.status == "success" else "red"
    console.print(f"  [{pay_color}]Payment:    {payment.status.upper()}[/{pay_color}]")

    return {
        "file":       path.name,
        "invoice_no": invoice.invoice_number or "—",
        "vendor":     invoice.vendor or "—",
        "total":      total_str,
        "validation": validation.passed,
        "approved":   approval.approved,
        "mismatch":   validation.passed != approval.approved,
        "flags":      validation.flags,
        "reason":     approval.final_reasoning,
    }


def main():
    setup_database()

    files = sorted(INVOICE_DIR.glob("invoice_*"))
    if not files:
        console.print(f"[red]No invoice files found in {INVOICE_DIR}[/red]")
        sys.exit(1)

    results = []
    for path in files:
        r = process(path)
        if r:
            results.append(r)

    # ── Summary table ─────────────────────────────────────────────────────────
    console.rule("[bold blue]Summary[/bold blue]")

    summary = Table(box=box.ROUNDED)
    summary.add_column("File",        style="cyan",  no_wrap=True)
    summary.add_column("Invoice #",   style="dim")
    summary.add_column("Total",       justify="right")
    summary.add_column("Validation",  justify="center")
    summary.add_column("Approval",    justify="center")
    summary.add_column("Mismatch",    justify="center")

    for r in results:
        val_cell  = "[green]PASS[/green]" if r["validation"] else "[red]FAIL[/red]"
        appr_cell = "[green]APPROVED[/green]" if r["approved"] else "[red]REJECTED[/red]"
        mis_cell  = "[bold red]⚠ YES[/bold red]" if r["mismatch"] else "[dim]—[/dim]"
        summary.add_row(r["file"], r["invoice_no"], r["total"], val_cell, appr_cell, mis_cell)

    console.print(summary)

    # ── Mismatch detail ───────────────────────────────────────────────────────
    mismatches = [r for r in results if r["mismatch"]]
    if mismatches:
        console.rule("[bold red]Mismatches[/bold red]")
        for r in mismatches:
            direction = (
                "Validation PASSED but VP REJECTED"
                if r["validation"] and not r["approved"]
                else "Validation FAILED but VP APPROVED"
            )
            console.print(f"\n[bold]{r['file']}[/bold] — [red]{direction}[/red]")
            if r["flags"]:
                console.print("  Validation flags:")
                for f in r["flags"]:
                    console.print(f"    [yellow]⚠[/yellow] {f}")
            console.print(f"  VP reasoning: {r['reason']}")
    else:
        console.print("\n[green]No mismatches — validation and approval are aligned on all invoices.[/green]")

    console.rule()


if __name__ == "__main__":
    main()
