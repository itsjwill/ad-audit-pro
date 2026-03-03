"""
Report Generator — PDF and Markdown audit reports for clients.

Generates polished, branded audit reports from audit results.
Supports PDF output (via fpdf2) and enhanced Markdown.

Usage:
    from tools.report_gen import generate_pdf_report, generate_markdown_report

    generate_pdf_report(audit_data, "google_audit_report.pdf")
    generate_markdown_report(audit_data, "google_audit_report.md")
"""

import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

try:
    from fpdf import FPDF
    HAS_FPDF = True
except ImportError:
    HAS_FPDF = False


# ──────────────────────────────────────────────────────────────
# Grade colors and styling
# ──────────────────────────────────────────────────────────────

GRADE_COLORS = {
    "A": (34, 139, 34),    # Forest Green
    "B": (50, 205, 50),    # Lime Green
    "C": (255, 165, 0),    # Orange
    "D": (255, 69, 0),     # Red-Orange
    "F": (220, 20, 60),    # Crimson
}

SEVERITY_COLORS = {
    "Critical": (220, 20, 60),
    "High": (255, 69, 0),
    "Medium": (255, 165, 0),
    "Low": (100, 149, 237),
}


class AuditPDFReport(FPDF):
    """Custom PDF class for audit reports."""

    def __init__(self, title: str = "Ad Account Audit Report"):
        super().__init__()
        self.report_title = title
        self.set_auto_page_break(auto=True, margin=25)

    def header(self):
        self.set_font("Helvetica", "B", 10)
        self.set_text_color(128, 128, 128)
        self.cell(0, 8, self.report_title, align="L")
        self.cell(0, 8, datetime.now().strftime("%Y-%m-%d"), align="R", new_x="LMARGIN", new_y="NEXT")
        self.line(10, self.get_y(), 200, self.get_y())
        self.ln(5)

    def footer(self):
        self.set_y(-20)
        self.set_font("Helvetica", "I", 8)
        self.set_text_color(128, 128, 128)
        self.cell(0, 10, f"Page {self.page_no()}/{{nb}}", align="C")

    def add_cover_page(self, platform: str, score: float, grade: str,
                       account_name: str = None):
        """Add a branded cover page with the health score."""
        self.add_page()
        self.ln(40)

        # Title
        self.set_font("Helvetica", "B", 28)
        self.set_text_color(30, 30, 30)
        self.cell(0, 15, f"{platform.title()} Ads", align="C", new_x="LMARGIN", new_y="NEXT")

        self.set_font("Helvetica", "", 20)
        self.cell(0, 12, "Health Score Report", align="C", new_x="LMARGIN", new_y="NEXT")

        if account_name:
            self.ln(5)
            self.set_font("Helvetica", "I", 14)
            self.set_text_color(100, 100, 100)
            self.cell(0, 10, account_name, align="C", new_x="LMARGIN", new_y="NEXT")

        self.ln(20)

        # Score circle (simulated with text)
        color = GRADE_COLORS.get(grade, (100, 100, 100))
        self.set_font("Helvetica", "B", 72)
        self.set_text_color(*color)
        self.cell(0, 40, f"{score:.0f}", align="C", new_x="LMARGIN", new_y="NEXT")

        self.set_font("Helvetica", "B", 24)
        self.cell(0, 15, f"Grade: {grade}", align="C", new_x="LMARGIN", new_y="NEXT")

        # Grade meaning
        self.ln(10)
        grade_labels = {
            "A": "Excellent — Minor optimizations only",
            "B": "Good — Some improvement opportunities",
            "C": "Needs Improvement — Notable issues",
            "D": "Poor — Significant problems present",
            "F": "Critical — Urgent intervention required",
        }
        self.set_font("Helvetica", "", 14)
        self.set_text_color(80, 80, 80)
        self.cell(0, 10, grade_labels.get(grade, ""), align="C", new_x="LMARGIN", new_y="NEXT")

        # Date
        self.ln(20)
        self.set_font("Helvetica", "", 11)
        self.set_text_color(128, 128, 128)
        self.cell(0, 8, f"Generated: {datetime.now().strftime('%B %d, %Y')}", align="C", new_x="LMARGIN", new_y="NEXT")

    def add_executive_summary(self, summary: dict):
        """Add executive summary section."""
        self.add_page()
        self.set_font("Helvetica", "B", 18)
        self.set_text_color(30, 30, 30)
        self.cell(0, 12, "Executive Summary", new_x="LMARGIN", new_y="NEXT")
        self.ln(5)

        self.set_font("Helvetica", "", 11)
        self.set_text_color(50, 50, 50)

        # Key metrics row
        metrics = summary.get("key_metrics", {})
        if metrics:
            self.set_font("Helvetica", "B", 11)
            self.cell(47, 8, "Metric", border=1, align="C")
            self.cell(47, 8, "Value", border=1, align="C")
            self.cell(47, 8, "Benchmark", border=1, align="C")
            self.cell(47, 8, "Status", border=1, align="C", new_x="LMARGIN", new_y="NEXT")

            self.set_font("Helvetica", "", 10)
            for metric, data in metrics.items():
                self.cell(47, 7, metric, border=1)
                self.cell(47, 7, str(data.get("value", "")), border=1, align="C")
                self.cell(47, 7, str(data.get("benchmark", "")), border=1, align="C")
                status = data.get("status", "N/A")
                color = {"PASS": (34, 139, 34), "WARNING": (255, 165, 0), "FAIL": (220, 20, 60)}
                self.set_text_color(*color.get(status, (50, 50, 50)))
                self.cell(47, 7, status, border=1, align="C", new_x="LMARGIN", new_y="NEXT")
                self.set_text_color(50, 50, 50)

        # Summary text
        if summary.get("text"):
            self.ln(8)
            self.multi_cell(0, 6, summary["text"])

    def add_category_breakdown(self, categories: dict):
        """Add category score breakdown."""
        self.add_page()
        self.set_font("Helvetica", "B", 18)
        self.set_text_color(30, 30, 30)
        self.cell(0, 12, "Category Breakdown", new_x="LMARGIN", new_y="NEXT")
        self.ln(5)

        # Header
        self.set_font("Helvetica", "B", 10)
        self.set_fill_color(240, 240, 240)
        self.cell(60, 8, "Category", border=1, fill=True)
        self.cell(30, 8, "Weight", border=1, align="C", fill=True)
        self.cell(30, 8, "Score", border=1, align="C", fill=True)
        self.cell(30, 8, "Pass", border=1, align="C", fill=True)
        self.cell(30, 8, "Fail", border=1, align="C", fill=True, new_x="LMARGIN", new_y="NEXT")

        # Rows
        self.set_font("Helvetica", "", 10)
        for cat, data in categories.items():
            self.cell(60, 7, cat, border=1)
            self.cell(30, 7, f"{data.get('weight', 0)}%", border=1, align="C")

            score = data.get("score", 0)
            if score >= 80:
                self.set_text_color(34, 139, 34)
            elif score >= 60:
                self.set_text_color(255, 165, 0)
            else:
                self.set_text_color(220, 20, 60)
            self.cell(30, 7, f"{score:.0f}%", border=1, align="C")
            self.set_text_color(50, 50, 50)

            self.cell(30, 7, str(data.get("pass_count", 0)), border=1, align="C")
            self.cell(30, 7, str(data.get("fail_count", 0)), border=1, align="C", new_x="LMARGIN", new_y="NEXT")

    def add_findings(self, findings: list[dict], title: str = "Findings"):
        """Add detailed findings table."""
        self.add_page()
        self.set_font("Helvetica", "B", 18)
        self.set_text_color(30, 30, 30)
        self.cell(0, 12, title, new_x="LMARGIN", new_y="NEXT")
        self.ln(5)

        for finding in findings:
            severity = finding.get("severity", "Medium")
            result = finding.get("result", "N/A")
            color = SEVERITY_COLORS.get(severity, (100, 100, 100))

            # Check ID + Name
            self.set_font("Helvetica", "B", 10)
            self.set_text_color(*color)
            self.cell(15, 7, finding.get("id", ""))
            self.set_text_color(30, 30, 30)
            self.cell(0, 7, finding.get("name", ""), new_x="LMARGIN", new_y="NEXT")

            # Result badge
            result_color = {"PASS": (34, 139, 34), "WARNING": (255, 165, 0), "FAIL": (220, 20, 60)}
            self.set_font("Helvetica", "B", 9)
            self.set_text_color(*result_color.get(result, (100, 100, 100)))
            self.cell(20, 6, f"[{result}]")

            self.set_font("Helvetica", "", 9)
            self.set_text_color(80, 80, 80)
            self.cell(20, 6, f"Severity: {severity}")

            # Finding text
            if finding.get("finding"):
                self.set_font("Helvetica", "", 9)
                self.set_text_color(50, 50, 50)
                self.cell(0, 6, "", new_x="LMARGIN", new_y="NEXT")
                self.multi_cell(0, 5, f"  {finding['finding']}")

            # Recommendation
            if finding.get("recommendation"):
                self.set_font("Helvetica", "I", 9)
                self.set_text_color(0, 100, 0)
                self.multi_cell(0, 5, f"  Fix: {finding['recommendation']}")

            self.ln(3)

    def add_quick_wins(self, quick_wins: list[dict]):
        """Add Quick Wins section."""
        self.add_page()
        self.set_font("Helvetica", "B", 18)
        self.set_text_color(30, 30, 30)
        self.cell(0, 12, "Quick Wins (Fix in <15 Minutes)", new_x="LMARGIN", new_y="NEXT")
        self.ln(5)

        for i, win in enumerate(quick_wins, 1):
            self.set_font("Helvetica", "B", 11)
            self.set_text_color(30, 30, 30)
            self.cell(0, 8, f"{i}. {win.get('name', '')}", new_x="LMARGIN", new_y="NEXT")

            self.set_font("Helvetica", "", 10)
            self.set_text_color(80, 80, 80)
            if win.get("finding"):
                self.multi_cell(0, 5, f"   Issue: {win['finding']}")
            if win.get("recommendation"):
                self.set_text_color(0, 100, 0)
                self.multi_cell(0, 5, f"   Fix: {win['recommendation']}")
            if win.get("estimated_time"):
                self.set_text_color(100, 100, 100)
                self.cell(0, 5, f"   Time: ~{win['estimated_time']}", new_x="LMARGIN", new_y="NEXT")
            self.ln(3)


def generate_pdf_report(
    audit_data: dict,
    output_path: str = "audit_report.pdf",
) -> str:
    """
    Generate a complete PDF audit report.

    Args:
        audit_data: Dict containing:
            - platform: str
            - score: float
            - grade: str
            - account_name: str (optional)
            - categories: dict of category scores
            - findings: list of check results
            - quick_wins: list of quick win items
            - summary: dict with executive summary
        output_path: Where to save the PDF

    Returns path to generated PDF.
    """
    if not HAS_FPDF:
        raise ImportError("fpdf2 not installed. Run: pip install fpdf2")

    platform = audit_data.get("platform", "Multi-Platform")
    score = audit_data.get("score", 0)
    grade = audit_data.get("grade", "N/A")

    pdf = AuditPDFReport(title=f"{platform.title()} Ads Audit Report")
    pdf.alias_nb_pages()

    # Cover page
    pdf.add_cover_page(
        platform=platform,
        score=score,
        grade=grade,
        account_name=audit_data.get("account_name"),
    )

    # Executive summary
    if audit_data.get("summary"):
        pdf.add_executive_summary(audit_data["summary"])

    # Category breakdown
    if audit_data.get("categories"):
        pdf.add_category_breakdown(audit_data["categories"])

    # Quick wins
    quick_wins = audit_data.get("quick_wins", [])
    if quick_wins:
        pdf.add_quick_wins(quick_wins)

    # Detailed findings
    findings = audit_data.get("findings", [])
    if findings:
        # Critical/High first
        critical = [f for f in findings if f.get("severity") in ("Critical", "High")]
        if critical:
            pdf.add_findings(critical, "Critical & High Priority Issues")

        # Medium/Low
        other = [f for f in findings if f.get("severity") not in ("Critical", "High")]
        if other:
            pdf.add_findings(other, "Medium & Low Priority Items")

    pdf.output(output_path)
    logger.info("PDF report saved to: %s", output_path)
    return output_path


def generate_markdown_report(
    audit_data: dict,
    output_path: str = "audit_report.md",
) -> str:
    """
    Generate an enhanced Markdown audit report.
    """
    platform = audit_data.get("platform", "Multi-Platform")
    score = audit_data.get("score", 0)
    grade = audit_data.get("grade", "N/A")

    lines = [
        f"# {platform.title()} Ads — Audit Report",
        f"**Health Score: {score:.0f}/100 (Grade: {grade})**",
        f"*Generated: {datetime.now().strftime('%B %d, %Y')}*\n",
    ]

    if audit_data.get("account_name"):
        lines.insert(1, f"**Account: {audit_data['account_name']}**")

    # Executive Summary
    summary = audit_data.get("summary", {})
    if summary.get("text"):
        lines.extend(["## Executive Summary\n", summary["text"], ""])

    # Category Breakdown
    categories = audit_data.get("categories", {})
    if categories:
        lines.extend([
            "## Category Breakdown\n",
            "| Category | Weight | Score | Pass | Warn | Fail |",
            "|----------|--------|-------|------|------|------|",
        ])
        for cat, data in categories.items():
            lines.append(
                f"| {cat} | {data.get('weight', 0)}% | "
                f"{data.get('score', 0):.0f}% | "
                f"{data.get('pass_count', 0)} | "
                f"{data.get('warning_count', 0)} | "
                f"{data.get('fail_count', 0)} |"
            )
        lines.append("")

    # Quick Wins
    quick_wins = audit_data.get("quick_wins", [])
    if quick_wins:
        lines.append("## Quick Wins (Fix in <15 Minutes)\n")
        for i, win in enumerate(quick_wins, 1):
            lines.append(f"**{i}. {win.get('name', '')}**")
            if win.get("finding"):
                lines.append(f"- Issue: {win['finding']}")
            if win.get("recommendation"):
                lines.append(f"- Fix: {win['recommendation']}")
            if win.get("estimated_time"):
                lines.append(f"- Time: ~{win['estimated_time']}")
            lines.append("")

    # Detailed Findings
    findings = audit_data.get("findings", [])
    if findings:
        critical = [f for f in findings if f.get("severity") in ("Critical", "High")]
        if critical:
            lines.append("## Critical & High Priority Issues\n")
            lines.append("| ID | Check | Result | Severity |")
            lines.append("|----|-------|--------|----------|")
            for f in critical:
                lines.append(
                    f"| {f.get('id', '')} | {f.get('name', '')} | "
                    f"**{f.get('result', 'N/A')}** | {f.get('severity', '')} |"
                )
            lines.append("")

        other = [f for f in findings if f.get("severity") not in ("Critical", "High")]
        if other:
            lines.append("## All Findings\n")
            lines.append("| ID | Check | Result | Severity |")
            lines.append("|----|-------|--------|----------|")
            for f in other:
                lines.append(
                    f"| {f.get('id', '')} | {f.get('name', '')} | "
                    f"{f.get('result', 'N/A')} | {f.get('severity', '')} |"
                )
            lines.append("")

    content = "\n".join(lines)

    Path(output_path).write_text(content)
    logger.info("Markdown report saved to: %s", output_path)
    return output_path


# ──────────────────────────────────────────────────────────────
# Standalone usage
# ──────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import sys

    # Demo report
    demo_data = {
        "platform": "google",
        "score": 78,
        "grade": "B",
        "account_name": "Demo Account",
        "summary": {
            "text": "Your Google Ads account is performing well overall, with strong conversion tracking but some wasted spend on irrelevant search terms.",
        },
        "categories": {
            "Conversion Tracking": {"weight": 25, "score": 92, "pass_count": 10, "warning_count": 1, "fail_count": 0},
            "Wasted Spend": {"weight": 20, "score": 65, "pass_count": 5, "warning_count": 2, "fail_count": 1},
            "Account Structure": {"weight": 15, "score": 80, "pass_count": 9, "warning_count": 2, "fail_count": 1},
        },
        "quick_wins": [
            {"name": "Add negative keyword lists", "finding": "Only 1 negative list exists", "recommendation": "Create 3+ themed lists", "estimated_time": "10 min"},
            {"name": "Enable Enhanced Conversions", "finding": "Not enabled", "recommendation": "Turn on in Settings > Conversions", "estimated_time": "5 min"},
        ],
        "findings": [
            {"id": "G13", "name": "Search term audit recency", "result": "FAIL", "severity": "Critical", "finding": "Last review was 45 days ago"},
            {"id": "G42", "name": "Conversion actions defined", "result": "PASS", "severity": "Critical"},
        ],
    }

    fmt = sys.argv[1] if len(sys.argv) > 1 else "markdown"
    if fmt == "pdf":
        generate_pdf_report(demo_data, "demo_audit.pdf")
    else:
        generate_markdown_report(demo_data, "demo_audit.md")
    print(f"Demo {fmt} report generated.")
