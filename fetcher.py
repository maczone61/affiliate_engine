import os
import httpx
from typing import List, Dict
from database import product_recently_promoted, save_product

async def fetch_impact_physical_goods() -> List[Dict]:
    """Fetches discounted, in-stock physical consumer goods from Impact.com Catalogs."""
    sid = os.getenv("IMPACT_ACCOUNT_SID")
    token = os.getenv("IMPACT_AUTH_TOKEN")
    
    if not sid or not token:
        # High-converting fallback examples for immediate testing
        return [
            {
                "external_id": "imp_ergo_chair_01",
                "category": "physical",
                "name": "FlexiSpot C7 Ergonomic Mesh Office Chair",
                "description": "Dynamic lumbar support, breathable mesh, 4D armrests, rated 4.8/5 by remote workers.",
                "price": "$299.99 (25% OFF)",
                "commission_info": "8% per sale (~$24/sale, 30-day cookie)",
                "affiliate_url": "https://impact.com/track/example-flexispot",
                "image_url": "",
                "score": 9.2
            },
            {
                "external_id": "imp_espresso_02",
                "category": "physical",
                "name": "Breville Barista Express Espresso Machine",
                "description": "Integrated conical burr grinder, precise digital temperature control, microfoam milk texturing.",
                "price": "$599.95 (15% OFF)",
                "commission_info": "6% per sale (~$36/sale, 30-day cookie)",
                "affiliate_url": "https://impact.com/track/example-breville",
                "image_url": "",
                "score": 8.9
            }
        ]

    # Live Impact.com Catalog Items API call
    url = f"https://api.impact.com/Mediapartners/{sid}/Catalogs/ItemSearch"
    params = {
        "Query": "StockAvailability = 'InStock' AND DiscountPercentage >= 10",
        "PageSize": 10
    }
    async with httpx.AsyncClient() as client:
        resp = await client.get(url, params=params, auth=(sid, token), timeout=20.0)
        resp.raise_for_status()
        items = resp.json().get("Items", [])
        
        results = []
        for item in items:
            results.append({
                "external_id": f"imp_{item.get('Id')}",
                "category": "physical",
                "name": item.get("Name"),
                "description": item.get("Description", "")[:300],
                "price": f"${item.get('CurrentPrice')} ({item.get('DiscountPercentage', 0)}% OFF)",
                "commission_info": "Retail Commission (Impact)",
                "affiliate_url": item.get("Url"),
                "image_url": item.get("ImageUrl", ""),
                "score": float(item.get("DiscountPercentage", 10)) / 2.0
            })
        return results

async def fetch_partnerstack_saas() -> List[Dict]:
    """Fetches high-recurring-commission SaaS programs from PartnerStack."""
    api_key = os.getenv("PARTNERSTACK_API_KEY")
    
    if not api_key:
        return [
            {
                "external_id": "ps_notion_ai_01",
                "category": "saas",
                "name": "Notion Plus + AI Workspace",
                "description": "All-in-one workspace for docs, project tracking, and automated AI meeting summaries.",
                "price": "$10/user/mo",
                "commission_info": "50% recurring for 12 months",
                "affiliate_url": "https://partnerstack.com/track/example-notion",
                "image_url": "",
                "score": 9.6
            },
            {
                "external_id": "ps_descript_02",
                "category": "saas",
                "name": "Descript AI Video & Podcast Editor",
                "description": "Edit video by editing text, remove filler words in 1 click, studio-grade AI voice cleanup.",
                "price": "$16/mo",
                "commission_info": "30% recurring commission",
                "affiliate_url": "https://partnerstack.com/track/example-descript",
                "image_url": "",
                "score": 9.1
            }
        ]

    # Live PartnerStack Partner API call
    url = "https://api.partnerstack.com/api/v2/partnerships"
    headers = {"Authorization": f"Bearer {api_key}"}
    async with httpx.AsyncClient() as client:
        resp = await client.get(url, headers=headers, timeout=20.0)
        resp.raise_for_status()
        partnerships = resp.json().get("data", [])
        
        results = []
        for p in partnerships[:10]:
            team = p.get("team", {})
            link = p.get("link", {}).get("url", "")
            if link:
                results.append({
                    "external_id": f"ps_{p.get('key')}",
                    "category": "saas",
                    "name": team.get("name", "SaaS Tool"),
                    "description": team.get("description", "")[:300],
                    "price": "Subscription",
                    "commission_info": p.get("offers", [{}])[0].get("description", "Recurring SaaS Commission"),
                    "affiliate_url": link,
                    "image_url": team.get("logo_url", ""),
                    "score": 9.0
                })
        return results

async def discover_new_opportunities() -> List[int]:
    """Runs the dual-track search, filters duplicates, and stores top winners."""
    physical = await fetch_impact_physical_goods()
    saas = await fetch_partnerstack_saas()
    
    all_candidates = sorted(physical + saas, key=lambda x: x["score"], reverse=True)
    saved_ids = []
    
    for item in all_candidates:
        if not product_recently_promoted(item["external_id"], days=90):
            pid = save_product(item)
            if pid:
                saved_ids.append(pid)
    return saved_ids
