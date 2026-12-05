import os
import json
import textwrap
from datetime import datetime, timedelta
from typing import Dict
from PIL import Image, ImageDraw, ImageFont
from google import genai
from google.genai import types
from pydantic import BaseModel

os.makedirs("static/media", exist_ok=True)

class SocialDraft(BaseModel):
    hook: str
    post_body: str
    first_comment_with_link: str

def create_promo_graphic(product: Dict, hook: str, filename: str) -> str:
    """Generates a clean, high-contrast 1080x1080 social card locally."""
    filepath = f"static/media/{filename}.png"
    bg_color = (18, 24, 38) if product["category"] == "saas" else (32, 24, 38)
    accent_color = (56, 189, 248) if product["category"] == "saas" else (251, 146, 60)
    
    img = Image.new("RGB", (1080, 1080), color=bg_color)
    draw = ImageDraw.Draw(img)
    
    # Top badge
    badge_text = "SOFTWARE SPOTLIGHT" if product["category"] == "saas" else "TOP DEAL PICK"
    draw.rectangle([80, 80, 480, 145], fill=accent_color)
    draw.text((105, 98), badge_text, fill=(15, 23, 42))
    
    # Wrapped Title & Hook
    wrapped_name = textwrap.fill(product["name"], width=28)
    draw.text((80, 220), wrapped_name, fill=(255, 255, 255))
    
    wrapped_hook = textwrap.fill(f'"{hook}"', width=36)
    draw.text((80, 450), wrapped_hook, fill=(203, 213, 225))
    
    # Price & Disclosure footer
    draw.text((80, 820), f"Offer: {product['price']}", fill=accent_color)
    draw.text((80, 960), "Disclosure: Partner / Affiliate Recommendation", fill=(148, 163, 184))
    
    img.save(filepath)
    return filepath

def generate_platform_campaigns(product: Dict, day_offset: int = 1) -> list[Dict]:
    """Uses gemini-3.5-flash-lite to write platform-native, compliant affiliate posts."""
    client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))
    
    # Route products to the highest-converting platforms for their category
    if product["category"] == "saas":
        target_platforms = ["linkedin", "youtube", "facebook"]
    else:
        target_platforms = ["instagram", "facebook", "youtube"]
        
    campaigns = []
    
    for idx, platform in enumerate(target_platforms):
        prompt = f"""
        You are an expert affiliate marketer. Write a high-converting, genuine social media post for {platform.upper()}.
        
        Product: {product['name']}
        Category: {product['category']}
        Details: {product['description']}
        Price/Offer: {product['price']}
        Affiliate Link: {product['affiliate_url']}
        
        STRICT RULES FOR ACCOUNT SAFETY & CONVERSION:
        1. NO hype, NO fake urgency, NO unverified medical or income promises. Focus on solving a real problem.
        2. DO NOT put the raw URL inside `post_body` (algorithms suppress posts with external links). Instead, tell readers to check the link in the first comment (or bio for Instagram).
        3. `first_comment_with_link` MUST include a clear FTC disclosure ("Disclosure: As an affiliate, I earn from qualifying purchases at no extra cost to you.") followed by the exact Affiliate Link.
        4. For YouTube, write a punchy 45-second YouTube Shorts voiceover script in `post_body`.
        """
        
        response = client.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents=prompt,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=SocialDraft,
                temperature=0.7
            )
        )
        
        draft = json.loads(response.text)
        media_path = create_promo_graphic(
            product, 
            draft["hook"], 
            f"prod_{product['id']}_{platform}"
        )
        
        # Space posts out across the week so accounts look natural
        scheduled_time = (datetime.utcnow() + timedelta(days=day_offset + idx)).isoformat()
        
        campaigns.append({
            "product_id": product["id"],
            "platform": platform,
            "hook": draft["hook"],
            "post_body": draft["post_body"],
            "first_comment": draft["first_comment_with_link"],
            "media_path": media_path,
            "scheduled_for": scheduled_time
        })
        
    return campaigns
