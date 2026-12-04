import os
import httpx
from typing import Dict

async def publish_to_social(campaign: Dict) -> bool:
    """Publishes approved content + first comment link via Unified Social API."""
    api_key = os.getenv("SOCIAL_API_KEY")
    
    if not api_key:
        # Simulation mode when no social API key is configured
        print(f"[SIMULATED PUBLISH] Platform: {campaign['platform'].upper()} | Product: {campaign['product_name']}")
        return True

    # Example integration with Ayrshare unified social publishing API
    url = "https://app.ayrshare.com/api/post"
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json"
    }
    
    payload = {
        "post": campaign["post_body"],
        "platforms": [campaign["platform"]],
        # Automatically posts the affiliate link + FTC disclosure as the first comment
        "firstComment": campaign["first_comment"]
    }
    
    async with httpx.AsyncClient() as client:
        resp = await client.post(url, json=payload, headers=headers, timeout=30.0)
        return resp.status_code == 200
