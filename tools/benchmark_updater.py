"""
Benchmark Auto-Updater — Keep industry benchmarks fresh.

Refreshes CPC, CTR, CVR, and ROAS benchmarks from authoritative
sources (WordStream, LocaliQ, Triple Whale). Adds version dates
so you know how fresh your data is.

Usage:
    from tools.benchmark_updater import update_benchmarks, check_freshness

    freshness = check_freshness()
    if freshness["days_old"] > 90:
        update_benchmarks()
"""

import json
import logging
import re
from datetime import datetime
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

try:
    import requests
    HAS_REQUESTS = True
except ImportError:
    HAS_REQUESTS = False

try:
    import anthropic
    HAS_ANTHROPIC = True
except ImportError:
    HAS_ANTHROPIC = False


BENCHMARKS_PATH = (
    Path.home() / ".claude" / "skills" / "ads" / "references" / "benchmarks.md"
)

BENCHMARK_SOURCES = [
    {
        "name": "WordStream Google Ads Benchmarks",
        "url": "https://www.wordstream.com/blog/ws/2022/05/09/google-ads-benchmarks",
        "platform": "google",
    },
    {
        "name": "WordStream Facebook Ads Benchmarks",
        "url": "https://www.wordstream.com/blog/ws/2017/02/28/facebook-advertising-benchmarks",
        "platform": "meta",
    },
    {
        "name": "LocaliQ Search Advertising Benchmarks",
        "url": "https://www.localiq.com/blog/search-advertising-benchmarks/",
        "platform": "google",
    },
]


def check_freshness(benchmarks_path: str = None) -> dict:
    """
    Check how fresh the current benchmarks are.

    Returns dict with last_updated date, days_old, and status.
    """
    path = Path(benchmarks_path) if benchmarks_path else BENCHMARKS_PATH

    if not path.exists():
        return {
            "last_updated": None,
            "days_old": 999,
            "status": "missing",
            "message": "Benchmarks file not found.",
        }

    content = path.read_text()

    # Look for update marker
    match = re.search(r"Updated:\s*(\d{4}-\d{2}-\d{2})", content)
    if match:
        last_updated = datetime.strptime(match.group(1), "%Y-%m-%d")
        days_old = (datetime.now() - last_updated).days
    else:
        # Fall back to file modification time
        mtime = datetime.fromtimestamp(path.stat().st_mtime)
        last_updated = mtime
        days_old = (datetime.now() - mtime).days

    if days_old <= 30:
        status = "fresh"
        message = f"Benchmarks are current ({days_old} days old)."
    elif days_old <= 90:
        status = "aging"
        message = f"Benchmarks are {days_old} days old. Consider refreshing."
    else:
        status = "stale"
        message = f"Benchmarks are {days_old} days old. Refresh recommended."

    return {
        "last_updated": last_updated.strftime("%Y-%m-%d"),
        "days_old": days_old,
        "status": status,
        "message": message,
    }


def fetch_benchmark_data(url: str) -> str:
    """Fetch benchmark page content."""
    if not HAS_REQUESTS:
        raise ImportError("requests not installed.")

    try:
        resp = requests.get(url, timeout=30, headers={
            "User-Agent": "Mozilla/5.0 (compatible; AdAuditTool/1.0)"
        })
        resp.raise_for_status()
        return resp.text
    except requests.RequestException as e:
        logger.error("Failed to fetch %s: %s", url, e)
        return ""


def extract_benchmarks_with_ai(html_content: str, platform: str, source_name: str) -> dict:
    """Use Claude to extract structured benchmark data from HTML."""
    if not HAS_ANTHROPIC:
        logger.warning("anthropic SDK not available. Manual benchmark update required.")
        return {}

    # Truncate HTML to avoid token limits
    text = re.sub(r'<[^>]+>', ' ', html_content)  # Strip HTML tags
    text = re.sub(r'\s+', ' ', text)[:15000]  # Collapse whitespace, limit

    client = anthropic.Anthropic()
    response = client.messages.create(
        model="claude-haiku-4-5-20251001",
        max_tokens=2000,
        messages=[{
            "role": "user",
            "content": f"""Extract advertising benchmark data from this content.
Source: {source_name}
Platform: {platform}

Content:
{text}

Return JSON with this structure:
```json
{{
    "platform": "{platform}",
    "source": "{source_name}",
    "benchmarks": [
        {{
            "industry": "Industry Name",
            "avg_cpc": 1.23,
            "avg_ctr": 3.45,
            "avg_cvr": 6.78,
            "avg_cpm": 12.34,
            "avg_roas": null
        }}
    ]
}}
```

Only include data you can confidently extract. Use null for missing values.
Include as many industries as available in the source.""",
        }],
    )

    text = response.content[0].text
    if "```json" in text:
        text = text.split("```json")[1].split("```")[0]
    elif "```" in text:
        text = text.split("```")[1].split("```")[0]

    try:
        return json.loads(text.strip())
    except json.JSONDecodeError:
        logger.error("Failed to parse benchmark extraction")
        return {}


def update_benchmarks(
    benchmarks_path: str = None,
    sources: list[dict] = None,
) -> dict:
    """
    Update benchmarks from authoritative sources.

    Fetches latest data, extracts with AI, and updates the
    benchmarks.md reference file with a version date.
    """
    path = Path(benchmarks_path) if benchmarks_path else BENCHMARKS_PATH
    sources = sources or BENCHMARK_SOURCES

    all_benchmarks = {}
    errors = []

    for source in sources:
        logger.info("Fetching: %s", source["name"])
        html = fetch_benchmark_data(source["url"])
        if not html:
            errors.append(f"Failed to fetch {source['name']}")
            continue

        data = extract_benchmarks_with_ai(html, source["platform"], source["name"])
        if data and data.get("benchmarks"):
            platform = source["platform"]
            if platform not in all_benchmarks:
                all_benchmarks[platform] = []
            all_benchmarks[platform].extend(data["benchmarks"])
            logger.info("  Extracted %d industry benchmarks", len(data["benchmarks"]))
        else:
            errors.append(f"No data extracted from {source['name']}")

    if not all_benchmarks:
        return {
            "status": "failed",
            "errors": errors,
            "message": "Could not extract any benchmark data.",
        }

    # Generate updated benchmarks.md
    today = datetime.now().strftime("%Y-%m-%d")
    lines = [
        "# Industry Benchmarks by Platform",
        f"<!-- Updated: {today} -->",
        f"<!-- Auto-updated by benchmark_updater.py -->",
        "",
    ]

    for platform, benchmarks in all_benchmarks.items():
        lines.append(f"## {platform.title()} Ads Benchmarks\n")
        lines.append("| Industry | Avg CPC | Avg CTR | Avg CVR | Avg CPM | Avg ROAS |")
        lines.append("|----------|---------|---------|---------|---------|----------|")

        # Deduplicate by industry
        seen = set()
        for b in benchmarks:
            industry = b.get("industry", "Unknown")
            if industry in seen:
                continue
            seen.add(industry)

            cpc = f"${b['avg_cpc']:.2f}" if b.get("avg_cpc") else "—"
            ctr = f"{b['avg_ctr']:.2f}%" if b.get("avg_ctr") else "—"
            cvr = f"{b['avg_cvr']:.2f}%" if b.get("avg_cvr") else "—"
            cpm = f"${b['avg_cpm']:.2f}" if b.get("avg_cpm") else "—"
            roas = f"{b['avg_roas']:.1f}x" if b.get("avg_roas") else "—"

            lines.append(f"| {industry} | {cpc} | {ctr} | {cvr} | {cpm} | {roas} |")

        lines.append("")

    # Read existing file to preserve any manually-added sections
    if path.exists():
        existing = path.read_text()
        # Check for manually-maintained sections after auto-generated ones
        manual_marker = "## Manual Benchmarks"
        if manual_marker in existing:
            manual_section = existing[existing.index(manual_marker):]
            lines.append(manual_section)

    content = "\n".join(lines)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)

    return {
        "status": "success",
        "updated": today,
        "platforms": list(all_benchmarks.keys()),
        "industries": sum(len(v) for v in all_benchmarks.values()),
        "errors": errors,
        "path": str(path),
    }


# ──────────────────────────────────────────────────────────────
# Standalone usage
# ──────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import sys

    logging.basicConfig(level=logging.INFO)

    if len(sys.argv) > 1 and sys.argv[1] == "check":
        freshness = check_freshness()
        print(f"Status: {freshness['status']}")
        print(f"Last Updated: {freshness['last_updated']}")
        print(f"Days Old: {freshness['days_old']}")
        print(freshness['message'])
    else:
        print("Updating benchmarks from authoritative sources...")
        result = update_benchmarks()
        print(f"Status: {result['status']}")
        if result['status'] == 'success':
            print(f"Updated: {result['updated']}")
            print(f"Platforms: {', '.join(result['platforms'])}")
            print(f"Industries: {result['industries']}")
        if result.get('errors'):
            print(f"Errors: {', '.join(result['errors'])}")
