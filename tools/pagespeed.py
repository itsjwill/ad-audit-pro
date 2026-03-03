"""
Google PageSpeed Insights — Real Core Web Vitals from actual users.

Replaces synthetic Playwright measurements with real CrUX data
from Chrome users worldwide. Free API, 25K requests/day.

Usage:
    from tools.pagespeed import analyze_page, grade_page

    result = analyze_page("https://example.com")
    grades = grade_page(result)
    print(f"LCP: {result['lcp_ms']}ms ({grades['mobile_speed']})")
"""

import json
import logging
from typing import Optional

logger = logging.getLogger(__name__)

try:
    import requests
    HAS_REQUESTS = True
except ImportError:
    HAS_REQUESTS = False


API_URL = "https://www.googleapis.com/pagespeedonline/v5/runPagespeed"


def analyze_page(
    url: str,
    api_key: str = None,
    strategy: str = "mobile",
    categories: list[str] = None,
) -> dict:
    """
    Analyze a page using Google PageSpeed Insights API.

    Uses REAL Chrome User Experience Report (CrUX) data when available,
    falls back to Lighthouse synthetic measurement.

    Args:
        url: URL to analyze
        api_key: Google API key (optional but recommended for higher quota)
        strategy: "mobile" or "desktop"
        categories: List of categories to test. Default: performance + accessibility

    Returns dict with Core Web Vitals and audit scores.
    """
    if not HAS_REQUESTS:
        raise ImportError("requests not installed. Run: pip install requests")

    if categories is None:
        categories = ["performance", "accessibility"]

    params = {
        "url": url,
        "strategy": strategy,
    }
    # Add each category as separate param
    for cat in categories:
        params.setdefault("category", [])
    params["category"] = categories

    if api_key:
        params["key"] = api_key

    try:
        resp = requests.get(API_URL, params=params, timeout=60)
        resp.raise_for_status()
        data = resp.json()
    except requests.RequestException as e:
        logger.error("PageSpeed API error: %s", e)
        return {"url": url, "error": str(e)}

    result = {
        "url": url,
        "strategy": strategy,
        "error": None,
    }

    # ── Real User Data (CrUX) ──
    crux = data.get("loadingExperience", {})
    crux_metrics = crux.get("metrics", {})

    result["data_source"] = "real_users" if crux_metrics else "synthetic"
    result["origin_fallback"] = crux.get("origin_fallback", False)

    # Core Web Vitals from CrUX
    lcp = crux_metrics.get("LARGEST_CONTENTFUL_PAINT_MS", {})
    result["lcp_ms"] = lcp.get("percentile")
    result["lcp_category"] = lcp.get("category")  # FAST, AVERAGE, SLOW
    result["lcp_distributions"] = lcp.get("distributions", [])

    fid = crux_metrics.get("FIRST_INPUT_DELAY_MS", {})
    result["fid_ms"] = fid.get("percentile")
    result["fid_category"] = fid.get("category")

    cls = crux_metrics.get("CUMULATIVE_LAYOUT_SHIFT_SCORE", {})
    result["cls"] = cls.get("percentile")
    result["cls_category"] = cls.get("category")

    inp = crux_metrics.get("INTERACTION_TO_NEXT_PAINT", {})
    result["inp_ms"] = inp.get("percentile")
    result["inp_category"] = inp.get("category")

    fcp = crux_metrics.get("FIRST_CONTENTFUL_PAINT_MS", {})
    result["fcp_ms"] = fcp.get("percentile")
    result["fcp_category"] = fcp.get("category")

    ttfb = crux_metrics.get("EXPERIMENTAL_TIME_TO_FIRST_BYTE", {})
    result["ttfb_ms"] = ttfb.get("percentile")
    result["ttfb_category"] = ttfb.get("category")

    # ── Lighthouse Scores ──
    lighthouse = data.get("lighthouseResult", {})
    lh_categories = lighthouse.get("categories", {})

    result["lighthouse_performance"] = (
        lh_categories.get("performance", {}).get("score", 0) * 100
        if lh_categories.get("performance")
        else None
    )
    result["lighthouse_accessibility"] = (
        lh_categories.get("accessibility", {}).get("score", 0) * 100
        if lh_categories.get("accessibility")
        else None
    )
    result["lighthouse_seo"] = (
        lh_categories.get("seo", {}).get("score", 0) * 100
        if lh_categories.get("seo")
        else None
    )
    result["lighthouse_best_practices"] = (
        lh_categories.get("best-practices", {}).get("score", 0) * 100
        if lh_categories.get("best-practices")
        else None
    )

    # ── Key Lighthouse Audits ──
    audits = lighthouse.get("audits", {})

    # Render-blocking resources
    render_blocking = audits.get("render-blocking-resources", {})
    result["render_blocking_count"] = len(
        render_blocking.get("details", {}).get("items", [])
    )
    result["render_blocking_ms"] = render_blocking.get(
        "numericValue"
    )

    # Image optimization
    unoptimized = audits.get("uses-optimized-images", {})
    result["unoptimized_images"] = len(
        unoptimized.get("details", {}).get("items", [])
    )

    # Unused JS/CSS
    unused_js = audits.get("unused-javascript", {})
    result["unused_js_bytes"] = unused_js.get("numericValue", 0)

    unused_css = audits.get("unused-css-rules", {})
    result["unused_css_bytes"] = unused_css.get("numericValue", 0)

    # DOM size
    dom_size = audits.get("dom-size", {})
    result["dom_elements"] = dom_size.get("numericValue", 0)

    # Total page weight
    total_bytes = audits.get("total-byte-weight", {})
    result["total_bytes"] = total_bytes.get("numericValue", 0)
    result["total_mb"] = round(result["total_bytes"] / 1_048_576, 2)

    return result


def grade_page(result: dict) -> dict:
    """
    Grade a page against ad audit criteria (G59-G61).

    Maps PageSpeed results to the audit check system.
    """
    grades = {}

    # G59: Mobile Speed (LCP)
    lcp = result.get("lcp_ms")
    if lcp:
        if lcp < 2500:
            grades["G59_mobile_speed"] = "PASS"
        elif lcp < 4000:
            grades["G59_mobile_speed"] = "WARNING"
        else:
            grades["G59_mobile_speed"] = "FAIL"

    # CLS threshold
    cls = result.get("cls")
    if cls is not None:
        # CLS is reported as percentile * 100 in PageSpeed API
        cls_val = cls / 100 if cls > 1 else cls
        if cls_val < 0.1:
            grades["cls"] = "PASS"
        elif cls_val < 0.25:
            grades["cls"] = "WARNING"
        else:
            grades["cls"] = "FAIL"

    # INP (replaces FID in 2024+)
    inp = result.get("inp_ms")
    if inp:
        if inp < 200:
            grades["inp"] = "PASS"
        elif inp < 500:
            grades["inp"] = "WARNING"
        else:
            grades["inp"] = "FAIL"

    # TTFB
    ttfb = result.get("ttfb_ms")
    if ttfb:
        if ttfb < 800:
            grades["ttfb"] = "PASS"
        elif ttfb < 1800:
            grades["ttfb"] = "WARNING"
        else:
            grades["ttfb"] = "FAIL"

    # Performance score
    perf = result.get("lighthouse_performance")
    if perf is not None:
        if perf >= 90:
            grades["lighthouse_performance"] = "PASS"
        elif perf >= 50:
            grades["lighthouse_performance"] = "WARNING"
        else:
            grades["lighthouse_performance"] = "FAIL"

    # Page weight
    total_mb = result.get("total_mb", 0)
    if total_mb:
        if total_mb < 2:
            grades["page_weight"] = "PASS"
        elif total_mb < 5:
            grades["page_weight"] = "WARNING"
        else:
            grades["page_weight"] = "FAIL"

    return grades


def analyze_for_audit(
    url: str,
    api_key: str = None,
) -> dict:
    """
    Convenience function: analyze both mobile and desktop.

    Returns combined result for use in ad audit checks.
    """
    mobile = analyze_page(url, api_key, strategy="mobile")
    desktop = analyze_page(url, api_key, strategy="desktop")

    mobile_grades = grade_page(mobile)
    desktop_grades = grade_page(desktop)

    return {
        "url": url,
        "mobile": mobile,
        "desktop": desktop,
        "mobile_grades": mobile_grades,
        "desktop_grades": desktop_grades,
        "data_source": mobile.get("data_source", "unknown"),
        "summary": {
            "mobile_lcp": mobile.get("lcp_ms"),
            "desktop_lcp": desktop.get("lcp_ms"),
            "mobile_cls": mobile.get("cls"),
            "mobile_inp": mobile.get("inp_ms"),
            "mobile_performance": mobile.get("lighthouse_performance"),
            "desktop_performance": desktop.get("lighthouse_performance"),
            "page_weight_mb": mobile.get("total_mb"),
            "overall_verdict": "PASS" if all(
                v == "PASS" for v in mobile_grades.values()
            ) else "NEEDS_WORK",
        },
    }


# ──────────────────────────────────────────────────────────────
# Standalone usage
# ──────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import os
    import sys

    if len(sys.argv) < 2:
        print("Usage: python pagespeed.py <url> [api_key]")
        sys.exit(1)

    url = sys.argv[1]
    key = sys.argv[2] if len(sys.argv) > 2 else os.environ.get("GOOGLE_API_KEY")

    logging.basicConfig(level=logging.INFO)
    result = analyze_for_audit(url, key)

    print(f"\nPageSpeed Analysis: {url}")
    print(f"Data Source: {result['data_source']}")
    print(f"\nMobile:")
    print(f"  LCP: {result['summary']['mobile_lcp']}ms")
    print(f"  CLS: {result['summary']['mobile_cls']}")
    print(f"  INP: {result['summary']['mobile_inp']}ms")
    print(f"  Performance: {result['summary']['mobile_performance']}")
    print(f"\nDesktop:")
    print(f"  LCP: {result['summary']['desktop_lcp']}ms")
    print(f"  Performance: {result['summary']['desktop_performance']}")
    print(f"\nPage Weight: {result['summary']['page_weight_mb']}MB")
    print(f"Verdict: {result['summary']['overall_verdict']}")

    print(f"\nMobile Grades:")
    for check, grade in result["mobile_grades"].items():
        print(f"  [{grade}] {check}")
