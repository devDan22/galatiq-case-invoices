"""
Pipeline orchestrator — chains ingestion → validation → approval → payment
and renders structured output via Rich.
"""
from rich import box
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from models import ProcessingResult
import agents.ingestion  as ingestion_agent
import agents.validation as validation_agent
import agents.approval   as approval_agent
import agents.payment    as payment_agent

console = Console()


def _invoice_table(invoice) -> Table:
    t = Table(title="Extracted Invoice", box=box.ROUNDED, show_header=False)
    t.add_column("Field",  style="cyan",    min_width=14)
    t.add_column("Value",  style="default", min_width=30)

    t.add_row("Invoice #", invoice.invoice_number or "[dim]—[/dim]")
    t.add_row("Vendor",    invoice.vendor          or "[dim]—[/dim]")
    t.add_row("Date",      invoice.date            or "[dim]—[/dim]")
    t.add_row("Due Date",  invoice.due_date        or "[dim]—[/dim]")

    total_str = (
        f"[bold]${invoice.total:,.2f}[/bold] {invoice.currency}"
        if invoice.total is not None else "[dim]unknown[/dim]"
    )
    t.add_row("Total", total_str)

    for item in invoice.items:
        price = f"  @ ${item.unit_price:,.2f}" if item.unit_price else ""
        t.add_row("  Item", f"{item.item}  ×{item.quantity:.0f}{price}")

    return t


def run(invoice_path: str) -> ProcessingResult:
    console.rule("[bold blue]Galatiq Invoice Processing[/bold blue]")
    console.print(f"\n[dim]File:[/dim] [cyan]{invoice_path}[/cyan]\n")

    # ── Stage 1: Ingestion ───────────────────────────────────────────────────
    with console.status("[bold cyan]Stage 1 — Ingesting invoice…[/bold cyan]"):
        invoice = ingestion_agent.run(invoice_path)

    console.print(_invoice_table(invoice))

    # ── Stage 2: Validation ──────────────────────────────────────────────────
    with console.status("[bold cyan]Stage 2 — Validating against inventory…[/bold cyan]"):
        validation = validation_agent.run(invoice)

    status = "[green]PASSED ✓[/green]" if validation.passed else "[red]FAILED ✗[/red]"
    console.print(f"\n[bold]Validation:[/bold] {status}")
    for check in validation.checks:
        if check.passed:
            icon = "[green]☑[/green]"
            line = f"  {icon}  {check.name}"
            if check.detail:
                line += f" [dim]({check.detail})[/dim]"
        else:
            icon = "[red]☒[/red]"
            line = f"  {icon}  {check.name}"
            if check.detail:
                line += f" [red]— {check.detail}[/red]"
        console.print(line)

    # ── Stage 3: Approval ────────────────────────────────────────────────────
    if not validation.passed:
        console.print("\n[dim]Stage 3 — Skipping VP review: validation failed.[/dim]")
        from models import ApprovalResult
        approval = ApprovalResult(
            approved=False,
            reasoning="Skipped — invoice failed validation.",
            final_reasoning=f"Auto-rejected: validation flagged {len(validation.flags)} issue(s).",
        )
    else:
        with console.status(
            "[bold cyan]Stage 3 — VP approval review (reflection loop)…[/bold cyan]"
        ):
            approval = approval_agent.run(invoice, validation)

    approval_color = "green" if approval.approved else "red"
    approval_label = "APPROVED ✓" if approval.approved else "REJECTED ✗"
    console.print(f"\n[bold]Approval:[/bold] [{approval_color}]{approval_label}[/{approval_color}]")

    console.print(
        Panel(
            f"[bold]Assessment[/bold]\n{approval.reasoning}\n\n"
            f"[bold]Decision[/bold]\n{approval.final_reasoning}",
            title="VP Review",
            border_style="blue",
            padding=(1, 2),
        )
    )

    # ── Stage 4: Payment ─────────────────────────────────────────────────────
    with console.status("[bold cyan]Stage 4 — Processing payment…[/bold cyan]"):
        payment = payment_agent.run(invoice, approval)

    pay_color = "green" if payment.status == "success" else "red"
    console.print(f"\n[bold]Payment:[/bold] [{pay_color}]{payment.status.upper()}[/{pay_color}]")
    console.print(f"  {payment.message}")

    # ── Summary ──────────────────────────────────────────────────────────────
    summary = Table(title="Summary", box=box.SIMPLE_HEAD)
    summary.add_column("Stage",  style="cyan")
    summary.add_column("Result", justify="center")
    summary.add_row("Ingestion",  "[green]✓[/green]")
    summary.add_row(
        "Validation",
        "[green]PASSED[/green]" if validation.passed else "[red]FAILED[/red]",
    )
    summary.add_row(
        "Approval",
        f"[{approval_color}]{approval_label}[/{approval_color}]",
    )
    summary.add_row(
        "Payment",
        f"[{pay_color}]{payment.status.upper()}[/{pay_color}]",
    )
    console.print(summary)
    console.rule()

    return ProcessingResult(
        invoice=invoice,
        validation=validation,
        approval=approval,
        payment=payment,
    )
