"""
Meta Marketing API Connector — Live ad account auditing.

Requires:
  - facebook-business SDK: pip install facebook-business
  - Access token with ads_read permission

Usage:
    from tools.connectors.meta_marketing import MetaAdsConnector

    connector = MetaAdsConnector(access_token="...", ad_account_id="act_123")
    data = connector.pull_audit_data()
    print(data["campaigns"])
"""

import json
import logging
from datetime import datetime, timedelta
from typing import Optional

logger = logging.getLogger(__name__)

try:
    from facebook_business.api import FacebookAdsApi
    from facebook_business.adobjects.adaccount import AdAccount
    from facebook_business.adobjects.campaign import Campaign
    from facebook_business.adobjects.adset import AdSet
    from facebook_business.adobjects.ad import Ad
    from facebook_business.adobjects.adcreative import AdCreative
    from facebook_business.adobjects.customaudience import CustomAudience
    from facebook_business.adobjects.adsinsights import AdsInsights
    HAS_META_SDK = True
except ImportError:
    HAS_META_SDK = False


class MetaAdsConnector:
    """Pull live Meta Ads data for auditing."""

    def __init__(self, access_token: str, ad_account_id: str, app_id: str = None,
                 app_secret: str = None):
        if not HAS_META_SDK:
            raise ImportError(
                "facebook-business SDK not installed. "
                "Run: pip install facebook-business"
            )

        FacebookAdsApi.init(app_id or "0", app_secret or "0", access_token)
        self.account = AdAccount(ad_account_id)
        self.account_id = ad_account_id

    def pull_audit_data(self, days: int = 30) -> dict:
        """
        Pull all data needed for a full 46-check Meta Ads audit.

        Returns dict with campaigns, adsets, ads, creatives,
        audiences, pixel health, and computed metrics.
        """
        logger.info("Pulling Meta Ads data for %s (last %d days)...",
                     self.account_id, days)

        date_range = {
            "since": (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d"),
            "until": datetime.now().strftime("%Y-%m-%d"),
        }

        data = {}
        data["campaigns"] = self._get_campaigns(date_range)
        data["adsets"] = self._get_adsets(date_range)
        data["ads"] = self._get_ads(date_range)
        data["creatives"] = self._get_creatives()
        data["audiences"] = self._get_audiences()
        data["account_insights"] = self._get_account_insights(date_range)
        data["pixel_health"] = self._get_pixel_health()
        data["computed"] = self._compute_audit_metrics(data)

        logger.info("Meta Ads data pull complete.")
        return data

    def _get_campaigns(self, date_range: dict) -> list[dict]:
        """Pull campaign-level data with performance metrics."""
        fields = [
            Campaign.Field.id,
            Campaign.Field.name,
            Campaign.Field.status,
            Campaign.Field.objective,
            Campaign.Field.buying_type,
            Campaign.Field.daily_budget,
            Campaign.Field.lifetime_budget,
            Campaign.Field.bid_strategy,
            Campaign.Field.special_ad_categories,
        ]
        campaigns = []
        try:
            for c in self.account.get_campaigns(fields=fields):
                campaign_data = dict(c)

                # Get insights for this campaign
                insights = c.get_insights(
                    fields=[
                        AdsInsights.Field.impressions,
                        AdsInsights.Field.clicks,
                        AdsInsights.Field.spend,
                        AdsInsights.Field.actions,
                        AdsInsights.Field.ctr,
                        AdsInsights.Field.cpc,
                        AdsInsights.Field.cpm,
                        AdsInsights.Field.frequency,
                        AdsInsights.Field.reach,
                    ],
                    params={"time_range": date_range},
                )
                for insight in insights:
                    campaign_data["insights"] = dict(insight)
                    break

                campaigns.append(campaign_data)
        except Exception as e:
            logger.error("Error fetching campaigns: %s", e)

        logger.info("  Campaigns: %d", len(campaigns))
        return campaigns

    def _get_adsets(self, date_range: dict) -> list[dict]:
        """Pull ad set level data with targeting and performance."""
        fields = [
            AdSet.Field.id,
            AdSet.Field.name,
            AdSet.Field.status,
            AdSet.Field.targeting,
            AdSet.Field.optimization_goal,
            AdSet.Field.billing_event,
            AdSet.Field.bid_amount,
            AdSet.Field.daily_budget,
            AdSet.Field.lifetime_budget,
            AdSet.Field.attribution_spec,
        ]
        adsets = []
        try:
            for adset in self.account.get_ad_sets(
                fields=fields,
                params={"limit": 500},
            ):
                adset_data = dict(adset)

                insights = adset.get_insights(
                    fields=[
                        AdsInsights.Field.impressions,
                        AdsInsights.Field.clicks,
                        AdsInsights.Field.spend,
                        AdsInsights.Field.actions,
                        AdsInsights.Field.ctr,
                        AdsInsights.Field.cpc,
                        AdsInsights.Field.frequency,
                        AdsInsights.Field.reach,
                    ],
                    params={"time_range": date_range},
                )
                for insight in insights:
                    adset_data["insights"] = dict(insight)
                    break

                adsets.append(adset_data)
        except Exception as e:
            logger.error("Error fetching ad sets: %s", e)

        logger.info("  Ad Sets: %d", len(adsets))
        return adsets

    def _get_ads(self, date_range: dict) -> list[dict]:
        """Pull ad-level data with creative info and performance."""
        fields = [
            Ad.Field.id,
            Ad.Field.name,
            Ad.Field.status,
            Ad.Field.creative,
            Ad.Field.adset_id,
            Ad.Field.campaign_id,
        ]
        ads = []
        try:
            for ad in self.account.get_ads(
                fields=fields,
                params={"limit": 500},
            ):
                ad_data = dict(ad)

                insights = ad.get_insights(
                    fields=[
                        AdsInsights.Field.impressions,
                        AdsInsights.Field.clicks,
                        AdsInsights.Field.spend,
                        AdsInsights.Field.actions,
                        AdsInsights.Field.ctr,
                        AdsInsights.Field.cpc,
                        AdsInsights.Field.frequency,
                    ],
                    params={"time_range": date_range},
                )
                for insight in insights:
                    ad_data["insights"] = dict(insight)
                    break

                ads.append(ad_data)
        except Exception as e:
            logger.error("Error fetching ads: %s", e)

        logger.info("  Ads: %d", len(ads))
        return ads

    def _get_creatives(self) -> list[dict]:
        """Pull creative details for format and fatigue analysis."""
        fields = [
            AdCreative.Field.id,
            AdCreative.Field.name,
            AdCreative.Field.title,
            AdCreative.Field.body,
            AdCreative.Field.image_url,
            AdCreative.Field.video_id,
            AdCreative.Field.call_to_action_type,
            AdCreative.Field.object_type,
        ]
        creatives = []
        try:
            for creative in self.account.get_ad_creatives(
                fields=fields,
                params={"limit": 500},
            ):
                creatives.append(dict(creative))
        except Exception as e:
            logger.error("Error fetching creatives: %s", e)

        logger.info("  Creatives: %d", len(creatives))
        return creatives

    def _get_audiences(self) -> list[dict]:
        """Pull custom audience data for overlap and targeting analysis."""
        fields = [
            CustomAudience.Field.id,
            CustomAudience.Field.name,
            CustomAudience.Field.subtype,
            CustomAudience.Field.approximate_count_lower_bound,
            CustomAudience.Field.approximate_count_upper_bound,
            CustomAudience.Field.data_source,
            CustomAudience.Field.delivery_status,
        ]
        audiences = []
        try:
            for audience in self.account.get_custom_audiences(fields=fields):
                audiences.append(dict(audience))
        except Exception as e:
            logger.error("Error fetching audiences: %s", e)

        logger.info("  Custom Audiences: %d", len(audiences))
        return audiences

    def _get_account_insights(self, date_range: dict) -> dict:
        """Pull account-level aggregated insights."""
        try:
            insights = self.account.get_insights(
                fields=[
                    AdsInsights.Field.impressions,
                    AdsInsights.Field.clicks,
                    AdsInsights.Field.spend,
                    AdsInsights.Field.actions,
                    AdsInsights.Field.ctr,
                    AdsInsights.Field.cpc,
                    AdsInsights.Field.cpm,
                    AdsInsights.Field.frequency,
                    AdsInsights.Field.reach,
                    AdsInsights.Field.unique_clicks,
                    AdsInsights.Field.cost_per_action_type,
                ],
                params={"time_range": date_range},
            )
            for insight in insights:
                return dict(insight)
        except Exception as e:
            logger.error("Error fetching account insights: %s", e)
        return {}

    def _get_pixel_health(self) -> dict:
        """Check pixel/CAPI health indicators."""
        health = {
            "pixel_id": None,
            "pixel_active": False,
            "capi_configured": False,
            "events_received_last_24h": 0,
            "event_match_quality": None,
        }

        try:
            pixels = self.account.get_ads_pixels(
                fields=["id", "name", "is_unavailable", "data_use_setting"]
            )
            for pixel in pixels:
                pixel_data = dict(pixel)
                health["pixel_id"] = pixel_data.get("id")
                health["pixel_active"] = not pixel_data.get("is_unavailable", True)

                # Get pixel stats
                try:
                    stats = pixel.get_stats(params={"aggregation": "event"})
                    for stat in stats:
                        health["events_received_last_24h"] += stat.get("count", 0)
                except Exception:
                    pass
                break
        except Exception as e:
            logger.error("Error fetching pixel health: %s", e)

        return health

    def _compute_audit_metrics(self, data: dict) -> dict:
        """Compute derived metrics for Meta audit checks."""
        metrics = {}

        # M01-M06: Pixel/CAPI health
        pixel = data.get("pixel_health", {})
        metrics["pixel_active"] = pixel.get("pixel_active", False)
        metrics["capi_configured"] = pixel.get("capi_configured", False)
        metrics["pixel_events_24h"] = pixel.get("events_received_last_24h", 0)

        # Creative diversity
        creatives = data.get("creatives", [])
        formats = set()
        for c in creatives:
            obj_type = c.get("object_type", "UNKNOWN")
            formats.add(obj_type)
        metrics["creative_formats"] = list(formats)
        metrics["creative_count"] = len(creatives)
        metrics["format_diversity"] = len(formats)

        # Learning phase / frequency
        adsets = data.get("adsets", [])
        high_frequency_count = 0
        learning_limited_count = 0
        total_adsets = 0
        for adset in adsets:
            if adset.get("status") != "ACTIVE":
                continue
            total_adsets += 1
            insights = adset.get("insights", {})
            freq = float(insights.get("frequency", 0))
            if freq > 3.0:
                high_frequency_count += 1

        metrics["total_active_adsets"] = total_adsets
        metrics["high_frequency_adsets"] = high_frequency_count

        # Audience overlap potential
        audiences = data.get("audiences", [])
        metrics["custom_audience_count"] = len(audiences)
        lookalike_count = sum(
            1 for a in audiences if a.get("subtype") == "LOOKALIKE"
        )
        metrics["lookalike_audience_count"] = lookalike_count

        # Campaign structure
        campaigns = data.get("campaigns", [])
        objectives = {}
        for c in campaigns:
            obj = c.get("objective", "UNKNOWN")
            objectives[obj] = objectives.get(obj, 0) + 1
        metrics["campaign_objectives"] = objectives
        metrics["campaign_count"] = len(campaigns)

        # Special Ad Categories
        special_cats = set()
        for c in campaigns:
            cats = c.get("special_ad_categories", [])
            special_cats.update(cats)
        metrics["special_ad_categories"] = list(special_cats)

        # Attribution settings
        attribution_windows = []
        for adset in adsets:
            attr = adset.get("attribution_spec", [])
            if attr:
                attribution_windows.append(str(attr))
        metrics["attribution_configs"] = len(set(attribution_windows))

        # Account-level spend
        account = data.get("account_insights", {})
        metrics["total_spend"] = float(account.get("spend", 0))
        metrics["total_impressions"] = int(account.get("impressions", 0))
        metrics["total_clicks"] = int(account.get("clicks", 0))
        metrics["avg_ctr"] = float(account.get("ctr", 0))
        metrics["avg_cpm"] = float(account.get("cpm", 0))

        return metrics

    def export_to_json(self, output_path: str = None, days: int = 30) -> str:
        """Pull data and save to JSON for offline analysis."""
        data = self.pull_audit_data(days=days)

        if not output_path:
            output_path = (
                f"meta_ads_audit_{self.account_id}_"
                f"{datetime.now().strftime('%Y%m%d')}.json"
            )

        with open(output_path, "w") as f:
            json.dump(data, f, indent=2, default=str)

        logger.info("Exported Meta audit data to %s", output_path)
        return output_path


# ──────────────────────────────────────────────────────────────
# Standalone usage
# ──────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import os
    import sys

    token = os.environ.get("META_ACCESS_TOKEN")
    account = sys.argv[1] if len(sys.argv) > 1 else None

    if not token or not account:
        print("Usage: META_ACCESS_TOKEN=... python meta_marketing.py <act_XXXXX>")
        sys.exit(1)

    logging.basicConfig(level=logging.INFO)
    connector = MetaAdsConnector(access_token=token, ad_account_id=account)
    output = connector.export_to_json()
    print(f"Audit data saved to: {output}")
