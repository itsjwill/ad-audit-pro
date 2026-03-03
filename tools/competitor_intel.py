"""
Automated Competitor Intelligence — Scrape and analyze competitor ads.

Pulls data from Meta Ad Library API, Google Ads Transparency Center,
and TikTok Creative Center. Analyzes creative themes, messaging
patterns, and identifies competitive gaps.

Usage:
    from tools.competitor_intel import CompetitorIntel

    intel = CompetitorIntel(meta_access_token="...")
    ads = intel.fetch_meta_ads(page_id="123456789")
    analysis = intel.analyze_creative_themes(ads)
"""

import json
import logging
import re
import time
from datetime import datetime, timedelta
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


class CompetitorIntel:
    """Automated competitor ad intelligence across platforms."""

    def __init__(self, meta_access_token: str = None):
        if not HAS_REQUESTS:
            raise ImportError("requests not installed. Run: pip install requests")
        self.meta_token = meta_access_token
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": "AdAuditTool/1.0"})

    # ──────────────────────────────────────────────────
    # Meta Ad Library API
    # ──────────────────────────────────────────────────

    def fetch_meta_ads(
        self,
        page_id: str = None,
        search_terms: str = None,
        country: str = "US",
        limit: int = 100,
        ad_type: str = "ALL",
    ) -> list[dict]:
        """
        Fetch ads from Meta Ad Library.

        Args:
            page_id: Facebook Page ID to get ads for
            search_terms: Search keywords across all ads
            country: ISO country code
            limit: Max ads to return
            ad_type: ALL, POLITICAL_AND_ISSUE_ADS, etc.

        Returns list of ad objects with creative, copy, and metadata.
        """
        if not self.meta_token:
            logger.warning("No Meta access token — using limited public API")
            return self._fetch_meta_ads_public(page_id, search_terms, country, limit)

        url = "https://graph.facebook.com/v22.0/ads_archive"
        params = {
            "ad_reached_countries": f'["{country}"]',
            "ad_active_status": "ACTIVE",
            "ad_type": ad_type,
            "fields": ",".join([
                "id", "ad_creation_time", "ad_delivery_start_time",
                "ad_creative_bodies", "ad_creative_link_captions",
                "ad_creative_link_descriptions", "ad_creative_link_titles",
                "page_id", "page_name",
                "publisher_platforms", "estimated_audience_size",
                "spend", "impressions", "currency",
            ]),
            "limit": min(limit, 100),
            "access_token": self.meta_token,
        }

        if page_id:
            params["search_page_ids"] = page_id
        if search_terms:
            params["search_terms"] = search_terms

        all_ads = []
        while len(all_ads) < limit:
            try:
                resp = self.session.get(url, params=params, timeout=30)
                resp.raise_for_status()
                data = resp.json()

                ads = data.get("data", [])
                if not ads:
                    break

                all_ads.extend(ads)

                # Pagination
                paging = data.get("paging", {})
                next_url = paging.get("next")
                if not next_url:
                    break
                url = next_url
                params = {}  # Next URL has params embedded

                time.sleep(0.5)  # Rate limit courtesy

            except requests.RequestException as e:
                logger.error("Meta Ad Library API error: %s", e)
                break

        logger.info("Fetched %d Meta ads", len(all_ads))
        return all_ads[:limit]

    def _fetch_meta_ads_public(
        self, page_id, search_terms, country, limit
    ) -> list[dict]:
        """Fallback: scrape public Meta Ad Library page."""
        logger.info(
            "Public Meta Ad Library scraping not implemented. "
            "Provide a META_ACCESS_TOKEN for API access, or use "
            "the Meta Ad Library manually: https://www.facebook.com/ads/library/"
        )
        return []

    # ──────────────────────────────────────────────────
    # Google Ads Transparency Center
    # ──────────────────────────────────────────────────

    def fetch_google_ads_transparency(
        self,
        advertiser_name: str = None,
        domain: str = None,
    ) -> dict:
        """
        Search Google Ads Transparency Center.

        Note: No official API exists. Returns search URL and instructions
        for manual research, plus any data extractable from public pages.
        """
        base_url = "https://adstransparency.google.com"

        result = {
            "search_url": None,
            "instructions": [],
            "advertiser_name": advertiser_name,
            "domain": domain,
        }

        if advertiser_name:
            result["search_url"] = (
                f"{base_url}/?region=US&text={advertiser_name.replace(' ', '+')}"
            )
        elif domain:
            result["search_url"] = (
                f"{base_url}/?region=US&domain={domain}"
            )

        result["instructions"] = [
            f"1. Visit: {result['search_url']}",
            "2. Click on the advertiser to see all their active ads",
            "3. Note: ad formats (text, image, video), geographic targeting, platforms",
            "4. Look for: messaging themes, CTAs, offers, creative styles",
            "5. Check date range — how long ads have been running (fatigue indicator)",
        ]

        return result

    # ──────────────────────────────────────────────────
    # TikTok Creative Center
    # ──────────────────────────────────────────────────

    def fetch_tiktok_top_ads(
        self,
        industry: str = None,
        country: str = "US",
        objective: str = None,
        limit: int = 20,
    ) -> dict:
        """
        Search TikTok Creative Center for top-performing ads.

        Note: No public API — returns search URL and analysis framework.
        """
        base_url = "https://ads.tiktok.com/business/creativecenter/inspiration/topads/pc/en"

        params = []
        if country:
            params.append(f"countryCode={country}")
        if industry:
            params.append(f"industry={industry}")
        if objective:
            params.append(f"objective={objective}")

        search_url = f"{base_url}?{'&'.join(params)}" if params else base_url

        return {
            "search_url": search_url,
            "instructions": [
                f"1. Visit: {search_url}",
                "2. Filter by your industry and objective",
                "3. Sort by 'Top Performing' to see winners",
                "4. Analyze: hook (first 2s), format (UGC vs branded), "
                "   duration, CTAs, trending sounds",
                "5. Save top 5 ads as creative references",
            ],
            "tiktok_creative_tips": [
                "Vertical 9:16 is mandatory",
                "Sound-on is the default — never run silent ads",
                "First 2 seconds = your hook (text overlay + movement)",
                "UGC/creator content outperforms branded 3:1",
                "Refresh creatives every 5-7 days (fastest fatigue cycle)",
            ],
        }

    # ──────────────────────────────────────────────────
    # AI-Powered Creative Theme Analysis
    # ──────────────────────────────────────────────────

    def analyze_creative_themes(
        self,
        ads: list[dict],
        competitor_name: str = "Competitor",
    ) -> dict:
        """
        Use Claude to analyze messaging themes across competitor ads.

        Takes Meta Ad Library data and extracts:
        - Messaging themes and frequency
        - CTA patterns
        - Value propositions
        - Tone analysis
        - Creative format distribution
        - Gaps and opportunities
        """
        if not HAS_ANTHROPIC:
            return self._analyze_themes_basic(ads, competitor_name)

        # Extract ad copy for analysis
        ad_copies = []
        for ad in ads[:50]:  # Limit to 50 for token efficiency
            bodies = ad.get("ad_creative_bodies", [])
            titles = ad.get("ad_creative_link_titles", [])
            descs = ad.get("ad_creative_link_descriptions", [])
            captions = ad.get("ad_creative_link_captions", [])

            copy = {
                "body": bodies[0] if bodies else "",
                "title": titles[0] if titles else "",
                "description": descs[0] if descs else "",
                "caption": captions[0] if captions else "",
                "platforms": ad.get("publisher_platforms", []),
                "start_date": ad.get("ad_delivery_start_time", ""),
            }
            if any(copy.values()):
                ad_copies.append(copy)

        if not ad_copies:
            return {"error": "No ad copy found to analyze"}

        prompt = f"""Analyze these {len(ad_copies)} ads from {competitor_name}.

AD DATA:
{json.dumps(ad_copies, indent=2)}

Provide analysis in this JSON format:
```json
{{
    "messaging_themes": [
        {{"theme": "...", "frequency": "X of Y ads", "example": "..."}}
    ],
    "cta_patterns": [
        {{"cta": "...", "frequency": "X of Y ads"}}
    ],
    "value_propositions": ["..."],
    "tone": "<professional/casual/urgent/educational/emotional>",
    "offers_used": ["..."],
    "pain_points_addressed": ["..."],
    "creative_volume": {len(ad_copies)},
    "platform_distribution": {{}},
    "refresh_frequency_estimate": "<days between new creatives>",
    "competitive_gaps": [
        "Messaging angles they're NOT using that could work"
    ],
    "opportunities": [
        "Specific ways to differentiate from this competitor"
    ]
}}
```"""

        client = anthropic.Anthropic()
        response = client.messages.create(
            model="claude-sonnet-4-6",
            max_tokens=3000,
            messages=[{"role": "user", "content": prompt}],
        )

        text = response.content[0].text
        if "```json" in text:
            text = text.split("```json")[1].split("```")[0]
        elif "```" in text:
            text = text.split("```")[1].split("```")[0]

        return json.loads(text.strip())

    def _analyze_themes_basic(self, ads: list[dict], competitor_name: str) -> dict:
        """Basic theme analysis without AI (fallback)."""
        themes = {}
        ctas = {}

        for ad in ads:
            bodies = ad.get("ad_creative_bodies", [])
            for body in bodies:
                body_lower = body.lower()

                # Detect CTAs
                cta_patterns = [
                    "shop now", "buy now", "learn more", "sign up",
                    "get started", "try free", "book now", "contact us",
                    "download", "subscribe", "claim", "order now",
                ]
                for cta in cta_patterns:
                    if cta in body_lower:
                        ctas[cta] = ctas.get(cta, 0) + 1

                # Detect themes
                theme_patterns = {
                    "price_value": ["save", "discount", "off", "free", "deal", "sale"],
                    "quality": ["premium", "best", "quality", "luxury", "exclusive"],
                    "urgency": ["limited", "hurry", "today", "now", "last chance"],
                    "trust": ["trusted", "rated", "reviews", "certified", "award"],
                    "innovation": ["new", "introducing", "revolutionary", "first"],
                }
                for theme, keywords in theme_patterns.items():
                    if any(kw in body_lower for kw in keywords):
                        themes[theme] = themes.get(theme, 0) + 1

        return {
            "competitor": competitor_name,
            "ad_count": len(ads),
            "messaging_themes": [
                {"theme": t, "frequency": f"{c} of {len(ads)} ads"}
                for t, c in sorted(themes.items(), key=lambda x: -x[1])
            ],
            "cta_patterns": [
                {"cta": c, "frequency": f"{n} ads"}
                for c, n in sorted(ctas.items(), key=lambda x: -x[1])
            ],
            "note": "Install anthropic SDK for AI-powered deep analysis",
        }

    # ──────────────────────────────────────────────────
    # Multi-Competitor Comparison
    # ──────────────────────────────────────────────────

    def compare_competitors(
        self,
        competitors: dict[str, str],
        country: str = "US",
    ) -> dict:
        """
        Compare multiple competitors side-by-side.

        Args:
            competitors: Dict of {name: page_id} for Meta
            country: ISO country code

        Returns comparison matrix.
        """
        results = {}
        for name, page_id in competitors.items():
            logger.info("Analyzing competitor: %s", name)
            ads = self.fetch_meta_ads(page_id=page_id, country=country)
            analysis = self.analyze_creative_themes(ads, name)
            results[name] = {
                "ad_count": len(ads),
                "analysis": analysis,
            }
            time.sleep(1)  # Rate limiting

        # Build comparison matrix
        all_themes = set()
        for name, data in results.items():
            themes = data["analysis"].get("messaging_themes", [])
            for t in themes:
                all_themes.add(t["theme"])

        comparison_matrix = {}
        for theme in all_themes:
            comparison_matrix[theme] = {}
            for name, data in results.items():
                themes = data["analysis"].get("messaging_themes", [])
                found = next((t for t in themes if t["theme"] == theme), None)
                comparison_matrix[theme][name] = found["frequency"] if found else "Not used"

        return {
            "competitors": results,
            "comparison_matrix": comparison_matrix,
            "total_ads_analyzed": sum(d["ad_count"] for d in results.values()),
        }


def generate_competitive_report(intel_data: dict) -> str:
    """Generate a markdown competitive intelligence report."""
    lines = [
        "# Competitive Ad Intelligence Report",
        f"*Generated: {datetime.now().strftime('%Y-%m-%d')}*\n",
    ]

    for name, data in intel_data.get("competitors", {}).items():
        analysis = data.get("analysis", {})
        lines.append(f"## {name}")
        lines.append(f"*Active Ads: {data['ad_count']}*\n")

        # Messaging themes
        themes = analysis.get("messaging_themes", [])
        if themes:
            lines.append("### Messaging Themes")
            lines.append("| Theme | Frequency |")
            lines.append("|-------|-----------|")
            for t in themes:
                lines.append(f"| {t['theme']} | {t['frequency']} |")

        # CTAs
        ctas = analysis.get("cta_patterns", [])
        if ctas:
            lines.append("\n### CTA Patterns")
            for c in ctas:
                lines.append(f"- **{c['cta']}** — {c['frequency']}")

        # Gaps
        gaps = analysis.get("competitive_gaps", [])
        if gaps:
            lines.append("\n### Competitive Gaps (Opportunities)")
            for g in gaps:
                lines.append(f"- {g}")

        lines.append("")

    # Comparison matrix
    matrix = intel_data.get("comparison_matrix", {})
    if matrix:
        names = list(next(iter(matrix.values())).keys()) if matrix else []
        lines.append("## Theme Comparison Matrix\n")
        header = "| Theme | " + " | ".join(names) + " |"
        separator = "|-------|" + "|".join(["--------"] * len(names)) + "|"
        lines.append(header)
        lines.append(separator)
        for theme, comps in matrix.items():
            row = f"| {theme} | " + " | ".join(
                comps.get(n, "—") for n in names
            ) + " |"
            lines.append(row)

    return "\n".join(lines)


# ──────────────────────────────────────────────────────────────
# Standalone usage
# ──────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import os
    import sys

    token = os.environ.get("META_ACCESS_TOKEN")

    if len(sys.argv) < 2:
        print("Usage: python competitor_intel.py <page_id_or_search_term>")
        print("  Set META_ACCESS_TOKEN env var for API access")
        sys.exit(1)

    logging.basicConfig(level=logging.INFO)
    intel = CompetitorIntel(meta_access_token=token)

    query = sys.argv[1]
    if query.isdigit():
        ads = intel.fetch_meta_ads(page_id=query)
    else:
        ads = intel.fetch_meta_ads(search_terms=query)

    if ads:
        analysis = intel.analyze_creative_themes(ads, query)
        print(json.dumps(analysis, indent=2))
    else:
        print("No ads found.")
