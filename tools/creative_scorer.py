"""
AI Creative Scorer — Vision-based ad creative analysis using Claude.

Scores ad creatives on 8 dimensions using computer vision, then
generates specific improvement recommendations and A/B test ideas.

Achieves parity with tools like AdCreative.ai ($29/mo) for free.

Usage:
    from tools.creative_scorer import score_creative, score_batch

    result = score_creative("ad_image.png", platform="meta", industry="ecommerce")
    print(f"Overall: {result['overall_score']}/100")
    print(result['improvements'])
"""

import base64
import json
import logging
import mimetypes
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

try:
    import anthropic
    HAS_ANTHROPIC = True
except ImportError:
    HAS_ANTHROPIC = False


# ──────────────────────────────────────────────────────────────
# Scoring dimensions and weights
# ──────────────────────────────────────────────────────────────

DIMENSIONS = {
    "headline_clarity": {
        "weight": 15,
        "description": "Is the value proposition immediately clear in <2 seconds?",
    },
    "cta_visibility": {
        "weight": 15,
        "description": "Is there a clear, visible call-to-action?",
    },
    "visual_hierarchy": {
        "weight": 12,
        "description": "Does the eye flow naturally from hook → value → CTA?",
    },
    "brand_consistency": {
        "weight": 10,
        "description": "Professional, cohesive look with consistent brand elements?",
    },
    "emotional_appeal": {
        "weight": 15,
        "description": "Does it trigger desire, curiosity, urgency, or trust?",
    },
    "mobile_readability": {
        "weight": 13,
        "description": "Is everything legible at phone screen size (375px wide)?",
    },
    "platform_fit": {
        "weight": 10,
        "description": "Does it look native to the platform? (UGC for TikTok, polished for LinkedIn)",
    },
    "text_image_ratio": {
        "weight": 10,
        "description": "Is text overlay within platform guidelines? (<20% for Meta)",
    },
}

PLATFORM_CONTEXT = {
    "meta": "Meta/Facebook/Instagram. Users scroll fast. UGC outperforms studio 3:1. Text overlay must be <20% of image area. Carousel and video get higher engagement. Advantage+ Shopping rewards creative volume (150+).",
    "google": "Google Ads (Display/YouTube/PMax). Search ads are text-only (skip visual analysis). Display ads need clear CTA and brand. YouTube thumbnails need high contrast and readable text.",
    "linkedin": "LinkedIn B2B platform. Professional tone. Thought Leader Ads perform well. Document ads get 5x engagement. Video under 30s. No emojis in ads.",
    "tiktok": "TikTok. Native-feel UGC content only. Vertical 9:16. Sound-on mandatory. First 2 seconds = hook. Spark Ads from creators outperform branded. No polished studio look.",
    "microsoft": "Microsoft/Bing Ads. Similar to Google Display. Multimedia Ads unique to Microsoft. Copilot integration opportunities. Professional audience skews older.",
}

INDUSTRY_CONTEXT = {
    "ecommerce": "E-commerce: Product should be clearly visible. Price anchoring (was/now) works. Social proof (reviews, star ratings) increases CVR. Free shipping callout. Lifestyle imagery outperforms product-only.",
    "saas": "SaaS: Show the UI/dashboard. Feature screenshots with annotations. Free trial/demo CTA. Problem → Solution framing. ROI stats or customer logos for trust.",
    "local_service": "Local service: Include phone number. Location/area served. Before/after if applicable. Trust badges (BBB, licensed, insured). Real team photos over stock.",
    "b2b": "B2B Enterprise: Case study data points. Logo walls for social proof. Whitepaper/guide lead magnets. ROI metrics. Professional tone, no hard sell.",
    "healthcare": "Healthcare: HIPAA-compliant imagery. No before/after (Meta policy). Trust badges (board certified). Empathetic tone. Patient testimonials (with consent).",
    "finance": "Finance: Regulatory disclaimers required. Trust signals critical. No guaranteed returns language. Professional, clean design. FDIC/SEC badges.",
    "real_estate": "Real estate: Property photos are key. Virtual tour CTA. Area/neighborhood highlights. Agent photo builds trust. Price range or 'Starting at' anchoring.",
}

SCORING_PROMPT = """You are an expert ad creative analyst with 10+ years in performance marketing.

Analyze this ad creative and score it on each dimension (1-10 scale).

**Platform:** {platform}
**Platform Context:** {platform_context}

**Industry:** {industry}
**Industry Context:** {industry_context}

## Score each dimension:

{dimensions_text}

## Response Format (JSON only):

```json
{{
    "scores": {{
        "headline_clarity": <1-10>,
        "cta_visibility": <1-10>,
        "visual_hierarchy": <1-10>,
        "brand_consistency": <1-10>,
        "emotional_appeal": <1-10>,
        "mobile_readability": <1-10>,
        "platform_fit": <1-10>,
        "text_image_ratio": <1-10>
    }},
    "overall_score": <0-100 weighted>,
    "grade": "<A/B/C/D/F>",
    "strengths": ["<top 2 things done well>"],
    "improvements": ["<top 3 specific, actionable improvements>"],
    "ab_test_ideas": ["<2 specific A/B tests to run>"],
    "fatigue_risk": "<low/medium/high — based on creative complexity and novelty>",
    "predicted_ctr_tier": "<below_average/average/above_average/top_performer>",
    "reasoning": "<2-3 sentence summary of overall assessment>"
}}
```

Be specific in improvements — not "improve the CTA" but "Change 'Learn More' to 'Get 50% Off Today' and increase button size to 44px minimum tap target."
"""


def _encode_image(image_path: str) -> tuple[str, str]:
    """Read and base64-encode an image file."""
    path = Path(image_path)
    if not path.exists():
        raise FileNotFoundError(f"Image not found: {image_path}")

    mime_type = mimetypes.guess_type(str(path))[0] or "image/png"
    with open(path, "rb") as f:
        data = base64.standard_b64encode(f.read()).decode("utf-8")
    return data, mime_type


def score_creative(
    image_path: str,
    platform: str = "meta",
    industry: str = "ecommerce",
    model: str = "claude-sonnet-4-6",
) -> dict:
    """
    Score an ad creative using Claude's vision capabilities.

    Args:
        image_path: Path to the ad image (PNG, JPG, WebP)
        platform: Target platform (meta, google, linkedin, tiktok, microsoft)
        industry: Business type for context-aware scoring
        model: Claude model to use

    Returns:
        Dict with scores, improvements, A/B test ideas, and reasoning.
    """
    if not HAS_ANTHROPIC:
        raise ImportError("anthropic SDK not installed. Run: pip install anthropic")

    image_data, mime_type = _encode_image(image_path)

    # Build dimension text
    dimensions_text = "\n".join(
        f"- **{name}** (weight: {dim['weight']}%): {dim['description']}"
        for name, dim in DIMENSIONS.items()
    )

    prompt = SCORING_PROMPT.format(
        platform=platform,
        platform_context=PLATFORM_CONTEXT.get(platform, "General advertising platform."),
        industry=industry,
        industry_context=INDUSTRY_CONTEXT.get(industry, "General business."),
        dimensions_text=dimensions_text,
    )

    client = anthropic.Anthropic()
    response = client.messages.create(
        model=model,
        max_tokens=2000,
        messages=[
            {
                "role": "user",
                "content": [
                    {
                        "type": "image",
                        "source": {
                            "type": "base64",
                            "media_type": mime_type,
                            "data": image_data,
                        },
                    },
                    {"type": "text", "text": prompt},
                ],
            }
        ],
    )

    # Parse JSON from response
    text = response.content[0].text
    # Extract JSON block
    if "```json" in text:
        text = text.split("```json")[1].split("```")[0]
    elif "```" in text:
        text = text.split("```")[1].split("```")[0]

    result = json.loads(text.strip())

    # Verify weighted score calculation
    if "scores" in result:
        weighted = sum(
            result["scores"].get(dim, 5) * (DIMENSIONS[dim]["weight"] / 100)
            for dim in DIMENSIONS
        )
        result["weighted_score"] = round(weighted * 10, 1)

    result["image_path"] = image_path
    result["platform"] = platform
    result["industry"] = industry

    return result


def score_batch(
    image_paths: list[str],
    platform: str = "meta",
    industry: str = "ecommerce",
    model: str = "claude-sonnet-4-6",
) -> list[dict]:
    """
    Score multiple ad creatives and rank them.

    Returns list sorted by overall_score descending.
    """
    results = []
    for i, path in enumerate(image_paths):
        logger.info("Scoring creative %d/%d: %s", i + 1, len(image_paths), path)
        try:
            result = score_creative(path, platform, industry, model)
            results.append(result)
        except Exception as e:
            logger.error("Failed to score %s: %s", path, e)
            results.append({"image_path": path, "error": str(e), "overall_score": 0})

    results.sort(key=lambda x: x.get("overall_score", 0), reverse=True)
    return results


def compare_creatives(
    image_paths: list[str],
    platform: str = "meta",
    industry: str = "ecommerce",
) -> dict:
    """
    Compare multiple creatives head-to-head with ranking.

    Returns summary with winner, ranking, and why.
    """
    results = score_batch(image_paths, platform, industry)

    comparison = {
        "winner": results[0] if results else None,
        "ranking": [
            {
                "rank": i + 1,
                "image": r.get("image_path"),
                "score": r.get("overall_score", 0),
                "grade": r.get("grade", "N/A"),
            }
            for i, r in enumerate(results)
        ],
        "total_scored": len([r for r in results if "error" not in r]),
        "avg_score": (
            sum(r.get("overall_score", 0) for r in results if "error" not in r)
            / max(1, len([r for r in results if "error" not in r]))
        ),
    }
    return comparison


# ──────────────────────────────────────────────────────────────
# Fatigue detection — compare creative over time
# ──────────────────────────────────────────────────────────────

def detect_fatigue(
    ctr_history: list[float],
    frequency: float = 0.0,
    days_running: int = 0,
) -> dict:
    """
    Detect creative fatigue from performance metrics.

    Args:
        ctr_history: List of daily CTR values (most recent last)
        frequency: Current ad frequency (avg times shown per person)
        days_running: How many days the creative has been running

    Returns:
        Dict with fatigue_level, signals, and recommendation.
    """
    signals = []
    fatigue_level = "low"

    # CTR decline detection
    if len(ctr_history) >= 7:
        recent_avg = sum(ctr_history[-7:]) / 7
        older_avg = sum(ctr_history[:7]) / max(1, min(7, len(ctr_history) - 7))
        if older_avg > 0:
            ctr_change = (recent_avg - older_avg) / older_avg * 100
            if ctr_change < -20:
                signals.append(f"CTR declined {ctr_change:.1f}% over 14 days")
                fatigue_level = "high"
            elif ctr_change < -10:
                signals.append(f"CTR declining {ctr_change:.1f}%")
                fatigue_level = "medium"

    # Frequency thresholds (platform-dependent)
    if frequency > 4.0:
        signals.append(f"Frequency {frequency:.1f}x — audience oversaturated")
        fatigue_level = "high"
    elif frequency > 2.5:
        signals.append(f"Frequency {frequency:.1f}x — approaching saturation")
        if fatigue_level == "low":
            fatigue_level = "medium"

    # Age-based fatigue
    if days_running > 30:
        signals.append(f"Creative running {days_running} days — refresh recommended")
        if fatigue_level == "low":
            fatigue_level = "medium"
    elif days_running > 60:
        signals.append(f"Creative running {days_running} days — likely fatigued")
        fatigue_level = "high"

    recommendations = {
        "low": "Creative performing well. Monitor weekly.",
        "medium": "Consider testing 2-3 new variations. Keep current as control.",
        "high": "Refresh immediately. Create 5+ new variations. Pause if CTR drops below 50% of peak.",
    }

    return {
        "fatigue_level": fatigue_level,
        "signals": signals,
        "recommendation": recommendations[fatigue_level],
    }


# ──────────────────────────────────────────────────────────────
# Standalone usage
# ──────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        print("Usage: python creative_scorer.py <image_path> [platform] [industry]")
        print("  Platforms: meta, google, linkedin, tiktok, microsoft")
        print("  Industries: ecommerce, saas, local_service, b2b, healthcare, finance")
        sys.exit(1)

    img = sys.argv[1]
    plat = sys.argv[2] if len(sys.argv) > 2 else "meta"
    ind = sys.argv[3] if len(sys.argv) > 3 else "ecommerce"

    logging.basicConfig(level=logging.INFO)
    result = score_creative(img, plat, ind)
    print(json.dumps(result, indent=2))
