import os
import re
import httpx
from typing import Dict

GRAPH_API_VERSION = "v27.0"


def _extract_first_url(text: str | None) -> str | None:
    if not text:
        return None
    match = re.search(r"https?://\S+", text)
    return match.group(0).rstrip(").,;\"'") if match else None


async def _publish_direct_facebook(campaign: Dict) -> bool:
    page_id = os.getenv("FB_PAGE_ID", "").strip()
    page_token = os.getenv("FB_PAGE_TOKEN", "").strip()
    if not page_id or not page_token:
        return False

    post_body = (campaign.get("post_body") or "").strip()
    first_comment = (campaign.get("first_comment") or "").strip()
    image_url = (campaign.get("image_url") or "").strip()

    # Keep link + disclosure visible in the Facebook post itself
    full_message = post_body
    if first_comment:
        full_message = f"{post_body}\n\n{first_comment}".strip()

    link_url = _extract_first_url(first_comment) or _extract_first_url(post_body)

    async with httpx.AsyncClient(timeout=45.0) as client:
        data = {}
        resp = None

        # 1. Try publishing as a photo post first if image_url is provided
        if image_url:
            photos_url = f"https://graph.facebook.com/{GRAPH_API_VERSION}/{page_id}/photos"
            photo_payload = {
                "url": image_url,
                "caption": full_message,
                "access_token": page_token,
            }
            resp = await client.post(photos_url, data=photo_payload)
            data = resp.json() if resp.headers.get("content-type", "").startswith("application/json") else {}

            if resp.status_code >= 400 or "error" in data:
                print(f"[FB PHOTO WARNING] Falling back to text post. Error: {data.get('error', resp.text)}")
                resp = None
                data = {}

        # 2. Fallback to normal text/link post if no image_url or photo upload failed
        if resp is None:
            feed_url = f"https://graph.facebook.com/{GRAPH_API_VERSION}/{page_id}/feed"
            payload = {
                "message": full_message,
                "access_token": page_token,
            }
            if link_url:
                payload["link"] = link_url

            resp = await client.post(feed_url, data=payload)
            data = resp.json() if resp.headers.get("content-type", "").startswith("application/json") else {}

            if resp.status_code >= 400 or "error" in data:
                print(f"[FB PUBLISH ERROR] {data.get('error', resp.text)}")
                return False

        post_id = data.get("post_id") or data.get("id")
        print(f"[FB PUBLISHED] Post ID: {post_id} | Product: {campaign.get('product_name')}")

        # Optionally post first_comment as a reply comment if needed
        if post_id and first_comment and os.getenv("FB_ADD_COMMENT", "false").lower() == "true":
            comment_url = f"https://graph.facebook.com/{GRAPH_API_VERSION}/{post_id}/comments"
            c_resp = await client.post(
                comment_url,
                data={"message": first_comment, "access_token": page_token},
            )
            if c_resp.status_code >= 400:
                print(f"[FB COMMENT WARNING] {c_resp.text}")

        return True


async def publish_to_social(campaign: Dict) -> bool:
    """Publishes approved content via Facebook Page API, Unified Social API, or simulation."""
    platform = (campaign.get("platform") or "").lower()

    if platform == "facebook" and os.getenv("FB_PAGE_ID") and os.getenv("FB_PAGE_TOKEN"):
        return await _publish_direct_facebook(campaign)

    api_key = os.getenv("SOCIAL_API_KEY")
    if not api_key:
        print(f"[SIMULATED PUBLISH] Platform: {platform.upper()} | Product: {campaign['product_name']}")
        return True

    url = "https://app.ayrshare.com/api/post"
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "post": campaign["post_body"],
        "platforms": [platform],
        "firstComment": campaign["first_comment"],
    }
    if campaign.get("image_url"):
        payload["mediaUrls"] = [campaign["image_url"]]

    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.post(url, json=payload, headers=headers)
        return resp.status_code == 200
