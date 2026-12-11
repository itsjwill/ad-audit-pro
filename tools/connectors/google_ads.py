"""
Google Ads API Connector — Live account auditing via GAQL.

Requires:
  - google-ads Python SDK: pip install google-ads
  - Developer token + OAuth credentials in config.yaml
  - Google Ads API v23+

Usage:
    from tools.connectors.google_ads import GoogleAdsConnector

    connector = GoogleAdsConnector("path/to/config.yaml")
    data = connector.pull_audit_data("1234567890")
    print(data["campaigns"])
"""

import json
import logging
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

try:
    from google.ads.googleads.client import GoogleAdsClient
    from google.ads.googleads.errors import GoogleAdsException
    HAS_GOOGLE_ADS = True
except ImportError:
    HAS_GOOGLE_ADS = False


# ──────────────────────────────────────────────────────────────
# GAQL Queries — one query per audit category
# ──────────────────────────────────────────────────────────────

QUERIES = {
    # Campaign-level performance (last 30 days)
    "campaigns": """
        SELECT
            campaign.id, campaign.name, campaign.status,
            campaign.advertising_channel_type,
            campaign.bidding_strategy_type,
            campaign_budget.amount_micros,
            metrics.impressions, metrics.clicks, metrics.cost_micros,
            metrics.conversions, metrics.conversions_value,
            metrics.search_impression_share,
            metrics.all_conversions,
            metrics.ctr, metrics.average_cpc
        FROM campaign
        WHERE segments.date DURING LAST_30_DAYS
            AND campaign.status != 'REMOVED'
        ORDER BY metrics.cost_micros DESC
    """,

    # Ad group performance
    "ad_groups": """
        SELECT
            ad_group.id, ad_group.name, ad_group.status,
            ad_group.type,
            campaign.id, campaign.name,
            metrics.impressions, metrics.clicks, metrics.cost_micros,
            metrics.conversions, metrics.ctr, metrics.average_cpc
        FROM ad_group
        WHERE segments.date DURING LAST_30_DAYS
            AND ad_group.status != 'REMOVED'
        ORDER BY metrics.cost_micros DESC
        LIMIT 500
    """,

    # Keyword performance + Quality Score
    "keywords": """
        SELECT
            ad_group_criterion.keyword.text,
            ad_group_criterion.keyword.match_type,
            ad_group_criterion.quality_info.quality_score,
            ad_group_criterion.quality_info.creative_quality_score,
            ad_group_criterion.quality_info.post_click_quality_score,
            ad_group_criterion.quality_info.search_predicted_ctr,
            ad_group_criterion.status,
            ad_group.name, campaign.name,
            metrics.impressions, metrics.clicks, metrics.cost_micros,
            metrics.conversions, metrics.ctr, metrics.average_cpc
        FROM keyword_view
        WHERE segments.date DURING LAST_30_DAYS
        ORDER BY metrics.cost_micros DESC
        LIMIT 1000
    """,

    # Search terms report (wasted spend detection)
    "search_terms": """
        SELECT
            search_term_view.search_term,
            search_term_view.status,
            campaign.name, ad_group.name,
            metrics.impressions, metrics.clicks, metrics.cost_micros,
            metrics.conversions, metrics.ctr
        FROM search_term_view
        WHERE segments.date DURING LAST_30_DAYS
        ORDER BY metrics.cost_micros DESC
        LIMIT 1000
    """,

    # Ad copy + RSA strength
    "ads": """
        SELECT
            ad_group_ad.ad.id,
            ad_group_ad.ad.type,
            ad_group_ad.ad.responsive_search_ad.headlines,
            ad_group_ad.ad.responsive_search_ad.descriptions,
            ad_group_ad.ad_strength,
            ad_group_ad.status,
            ad_group.name, campaign.name,
            metrics.impressions, metrics.clicks, metrics.ctr,
            metrics.conversions
        FROM ad_group_ad
        WHERE segments.date DURING LAST_30_DAYS
            AND ad_group_ad.status != 'REMOVED'
        ORDER BY metrics.impressions DESC
        LIMIT 500
    """,

    # Conversion actions
    "conversions": """
        SELECT
            conversion_action.id,
            conversion_action.name,
            conversion_action.type,
            conversion_action.status,
            conversion_action.category,
            conversion_action.tag_snippets,
            conversion_action.counting_type,
            conversion_action.attribution_model_settings.attribution_model,
            metrics.all_conversions,
            metrics.all_conversions_value
        FROM conversion_action
        ORDER BY metrics.all_conversions DESC
    """,

    # Extensions / assets
    "assets": """
        SELECT
            asset.id, asset.name, asset.type,
            asset.sitelink_asset.description1,
            asset.sitelink_asset.description2,
            asset.sitelink_asset.link_text,
            asset.callout_asset.callout_text,
            campaign.name
        FROM campaign_asset
        WHERE campaign.status = 'ENABLED'
    """,

    # Performance Max asset group completeness
    "pmax_assets": """
        SELECT
            asset_group.id, asset_group.name, asset_group.status,
            asset_group.ad_strength,
            campaign.name,
            metrics.impressions, metrics.clicks, metrics.conversions,
            metrics.cost_micros
        FROM asset_group
        WHERE segments.date DURING LAST_30_DAYS
        ORDER BY metrics.cost_micros DESC
    """,

    # Negative keyword lists
    "negative_keywords": """
        SELECT
            campaign_criterion.keyword.text,
            campaign_criterion.keyword.match_type,
            campaign_criterion.negative,
            campaign.name
        FROM campaign_criterion
        WHERE campaign_criterion.negative = TRUE
            AND campaign_criterion.type = 'KEYWORD'
    """,

    # Location targeting
    "locations": """
        SELECT
            campaign.name,
            campaign_criterion.location.geo_target_constant,
            campaign_criterion.negative
        FROM campaign_criterion
        WHERE campaign_criterion.type = 'LOCATION'
    """,

    # Change history (last 14 days — for audit recency checks)
    "change_history": """
        SELECT
            change_event.change_date_time,
            change_event.change_resource_type,
            change_event.resource_change_operation,
            change_event.user_email,
            change_event.client_type
        FROM change_event
        WHERE change_event.change_date_time >= '{fourteen_days_ago}'
        ORDER BY change_event.change_date_time DESC
        LIMIT 200
    """,
}


class GoogleAdsConnector:
    """Pull live Google Ads data for auditing via GAQL."""

    def __init__(self, config_path: str = "config.yaml"):
        if not HAS_GOOGLE_ADS:
            raise ImportError(
                "google-ads SDK not installed. Run: pip install google-ads"
            )

        self.client = GoogleAdsClient.load_from_storage(config_path, version="v23")
        self.ga_service = self.client.get_service("GoogleAdsService")

    def _query(self, customer_id: str, query_name: str) -> list[dict]:
        """Execute a GAQL query and return rows as dicts."""
        query = QUERIES[query_name].strip()

        # Template substitution
        if "{fourteen_days_ago}" in query:
            fourteen_days_ago = (datetime.now() - timedelta(days=14)).strftime(
                "%Y-%m-%d"
            )
            query = query.replace("{fourteen_days_ago}", fourteen_days_ago)

        rows = []
        try:
            response = self.ga_service.search(
                customer_id=customer_id, query=query
            )
            for row in response:
                rows.append(self._row_to_dict(row))
        except GoogleAdsException as ex:
            logger.error(
                "Google Ads API error for query '%s': %s",
                query_name,
                ex.failure.errors[0].message if ex.failure.errors else str(ex),
            )
            return []

        return rows

    def _row_to_dict(self, row) -> dict:
        """Convert a Google Ads API row to a flat dictionary."""
        result = {}

        def _extract(obj, prefix=""):
            for field in dir(obj):
                if field.startswith("_"):
                    continue
                try:
                    val = getattr(obj, field)
                    if callable(val):
                        continue
                    key = f"{prefix}{field}" if prefix else field
                    if hasattr(val, "DESCRIPTOR"):
                        _extract(val, f"{key}.")
                    else:
                        result[key] = val
                except (AttributeError, TypeError):
                    continue

        _extract(row)
        return result

    def pull_audit_data(self, customer_id: str) -> dict:
        """
        Pull all data needed for a full 74-check Google Ads audit.

        Returns a dict with keys matching QUERIES plus computed metrics.
        """
        customer_id = customer_id.replace("-", "")

        logger.info("Pulling Google Ads data for account %s...", customer_id)
        data = {}

        for query_name in QUERIES:
            logger.info("  Running query: %s", query_name)
            data[query_name] = self._query(customer_id, query_name)
            logger.info("  → %d rows", len(data[query_name]))

        # Computed metrics for audit checks
        data["computed"] = self._compute_audit_metrics(data)

        logger.info("Google Ads data pull complete. %d queries executed.",
                     len(QUERIES))
        return data

    def _compute_audit_metrics(self, data: dict) -> dict:
        """Compute derived metrics that map to specific audit checks."""
        metrics = {}

        # G20-G25: Quality Score analysis
        qs_scores = []
        low_qs_count = 0
        for kw in data.get("keywords", []):
            qs = kw.get("ad_group_criterion.quality_info.quality_score")
            if qs and qs > 0:
                qs_scores.append(qs)
                if qs <= 3:
                    low_qs_count += 1

        if qs_scores:
            metrics["avg_quality_score"] = sum(qs_scores) / len(qs_scores)
            metrics["low_qs_pct"] = low_qs_count / len(qs_scores) * 100
            metrics["qs_count"] = len(qs_scores)
        else:
            metrics["avg_quality_score"] = None
            metrics["low_qs_pct"] = None
            metrics["qs_count"] = 0

        # G13-G19: Wasted spend analysis
        total_cost = 0
        irrelevant_cost = 0
        for st in data.get("search_terms", []):
            cost = st.get("metrics.cost_micros", 0) / 1_000_000
            total_cost += cost
            status = st.get("search_term_view.status", "")
            if status == "EXCLUDED":
                irrelevant_cost += cost

        metrics["total_search_cost"] = total_cost
        metrics["wasted_spend_pct"] = (
            (irrelevant_cost / total_cost * 100) if total_cost > 0 else 0
        )

        # G14: Negative keyword count
        neg_kws = data.get("negative_keywords", [])
        metrics["negative_keyword_count"] = len(neg_kws)

        # G26-G35: RSA ad strength
        ad_strengths = {}
        for ad in data.get("ads", []):
            strength = ad.get("ad_group_ad.ad_strength", "UNSPECIFIED")
            ad_strengths[strength] = ad_strengths.get(strength, 0) + 1
        metrics["ad_strength_distribution"] = ad_strengths

        # G42-G49: Conversion tracking
        conv_actions = data.get("conversions", [])
        metrics["conversion_action_count"] = len(conv_actions)
        metrics["active_conversions"] = sum(
            1 for c in conv_actions
            if c.get("conversion_action.status") == "ENABLED"
        )

        # Campaign type breakdown
        types = {}
        for c in data.get("campaigns", []):
            ct = c.get("campaign.advertising_channel_type", "UNKNOWN")
            types[ct] = types.get(ct, 0) + 1
        metrics["campaign_types"] = types
        metrics["has_pmax"] = "PERFORMANCE_MAX" in types

        # Change history recency
        changes = data.get("change_history", [])
        metrics["recent_changes_count"] = len(changes)
        if changes:
            latest = changes[0].get("change_event.change_date_time", "")
            metrics["last_change_date"] = latest

        return metrics

    def export_to_json(self, customer_id: str, output_path: str = None) -> str:
        """Pull data and save to JSON for offline analysis."""
        data = self.pull_audit_data(customer_id)

        if not output_path:
            output_path = f"google_ads_audit_{customer_id}_{datetime.now().strftime('%Y%m%d')}.json"

        with open(output_path, "w") as f:
            json.dump(data, f, indent=2, default=str)

        logger.info("Exported audit data to %s", output_path)
        return output_path


# ──────────────────────────────────────────────────────────────
# Standalone usage
# ──────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        print("Usage: python google_ads.py <customer_id> [config.yaml]")
        print("  Pull live Google Ads data for auditing.")
        sys.exit(1)

    cid = sys.argv[1]
    cfg = sys.argv[2] if len(sys.argv) > 2 else "config.yaml"

    logging.basicConfig(level=logging.INFO)
    connector = GoogleAdsConnector(cfg)
    output = connector.export_to_json(cid)
    print(f"Audit data saved to: {output}")
