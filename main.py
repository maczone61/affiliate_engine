from contextlib import asynccontextmanager
from datetime import datetime, timezone
import os
import sqlite3
from urllib.parse import quote_plus
from zoneinfo import ZoneInfo

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from google import genai
import httpx

from publisher import publish_to_social  # noqa: F401

DB_PATH = os.getenv("DB_PATH", "affiliate_engine.db")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
CRON_SECRET = os.getenv("CRON_SECRET", "changeme123")
AFFILIATE_TAG = os.getenv("AFFILIATE_TAG", "bestdeal-20")
NICHE_TOPIC = os.getenv(
    "NICHE_TOPIC",
    "trending budget tech gadgets and home essentials under $50",
)

WEEKLY_CATEGORIES = {
    0: "Desk & Workspace Gadgets under $50",
    1: "Smart Home & Lighting Essentials under $50",
    2: "Kitchen & Coffee Upgrades under $50",
    3: "Phone, Audio & Travel Tech under $50",
    4: "Home Organization & Cleaning Tools under $50",
    5: "Fitness, Wellness & Everyday Carry under $50",
    6: "Car & Outdoor Accessories under $50",
}

GITHUB_RAW_BASE = (
    "https://raw.githubusercontent.com/maczone61/affiliate_engine/refs/heads/main"
)

CATEGORY_IMAGES = {
    "desk": f"{GITHUB_RAW_BASE}/assets/desk.jpg",
    "workspace": f"{GITHUB_RAW_BASE}/assets/desk.jpg",
    "smart home": f"{GITHUB_RAW_BASE}/assets/smart-home.jpg",
    "lighting": f"{GITHUB_RAW_BASE}/assets/smart-home.jpg",
    "kitchen": f"{GITHUB_RAW_BASE}/assets/coffee.jpg",
    "coffee": f"{GITHUB_RAW_BASE}/assets/coffee.jpg",
    "phone": f"{GITHUB_RAW_BASE}/assets/phone-travel.jpg",
    "audio": f"{GITHUB_RAW_BASE}/assets/phone-travel.jpg",
    "travel": f"{GITHUB_RAW_BASE}/assets/phone-travel.jpg",
    "organization": f"{GITHUB_RAW_BASE}/assets/organization.jpg",
    "cleaning": f"{GITHUB_RAW_BASE}/assets/organization.jpg",
    "fitness": f"{GITHUB_RAW_BASE}/assets/fitness.jpg",
    "wellness": f"{GITHUB_RAW_BASE}/assets/fitness.jpg",
    "car": f"{GITHUB_RAW_BASE}/assets/car-outdoor.jpg",
    "outdoor": f"{GITHUB_RAW_BASE}/assets/car-outdoor.jpg",
}

DEFAULT_REPO_IMAGE = f"{GITHUB_RAW_BASE}/assets/default.jpg"

genai_client = genai.Client(api_key=GEMINI_API_KEY) if GEMINI_API_KEY else None


def get_todays_category() -> str:
    now_dhaka = datetime.now(ZoneInfo("Asia/Dhaka"))
    return WEEKLY_CATEGORIES[now_dhaka.weekday()]


def get_repo_image_url(category: str) -> str:
    text = (category or "").lower()
    for key, url in CATEGORY_IMAGES.items():
        if key in text:
            return url
    return DEFAULT_REPO_IMAGE


def get_db():
    conn = sqlite3.connect(DB_PATH, timeout=15.0)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_db()
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS posts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            content TEXT NOT NULL,
            affiliate_url TEXT NOT NULL,
            image_url TEXT DEFAULT '',
            status TEXT DEFAULT 'PENDING',
            publish_result TEXT DEFAULT '',
            created_at TEXT NOT NULL
        )
        """
    )
    conn.commit()
    conn.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(title="Affiliate Engine", lifespan=lifespan)


def generate_deal_with_gemini() -> dict:
    """Generates a ready-to-publish Facebook deal post using Gemini."""
    today_category = get_todays_category()
    fallback_title = f"{today_category.split(' under ')[0]} Pick"
    fallback_query = quote_plus(today_category)
    fallback_url = f"https://www.amazon.com/s?k={fallback_query}&tag={AFFILIATE_TAG}"

    fallback = {
        "title": fallback_title,
        "content": (
            f"Looking for a smart upgrade in {today_category} without overspending? "
            "Check out today's top-rated value pick that saves time and money.\n\n"
            "#BestDeals #SmartShopping #DailyFinds #DealOfTheDay"
        ),
        "affiliate_url": fallback_url,
        "image_url": get_repo_image_url(today_category),
    }

    if not genai_client:
        return fallback

    prompt = (
        f"Write an engaging, high-converting Facebook Page post about ONE specific, popular product "
        f"in the category: {today_category} (overall store focus: {NICHE_TOPIC}). "
        "Keep it under 110 words, include 2-3 clear bullet benefits, a strong call to action, and 3-4 hashtags. "
        "Do not use markdown bolding (**). Do not include raw URLs."
    )

    try:
        response = genai_client.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents=prompt,
        )
        text = (response.text or "").strip()
        if not text:
            return fallback

        search_query = quote_plus(today_category)
        link = f"https://www.amazon.com/s?k={search_query}&tag={AFFILIATE_TAG}"

        first_line = text.splitlines()[0][:60]
        title = first_line or f"{today_category.split(' under ')[0]} Deal"
        return {
            "title": title,
            "content": text,
            "affiliate_url": link,
            "image_url": get_repo_image_url(today_category),
        }
    except Exception as exc:
        fallback["content"] += f"\n(Fallback used: {exc})"
        return fallback


def save_post(deal: dict, status: str = "PENDING") -> int:
    conn = get_db()
    cur = conn.execute(
        """
        INSERT INTO posts (title, content, affiliate_url, image_url, status, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            deal["title"],
            deal["content"],
            deal["affiliate_url"],
            deal.get("image_url", ""),
            status,
            datetime.now(timezone.utc).isoformat(),
        ),
    )
    post_id = cur.lastrowid
    conn.commit()
    conn.close()
    return post_id


async def execute_publish(post_id: int) -> dict:
    conn = get_db()
    try:
        row = conn.execute("SELECT * FROM posts WHERE id = ?", (post_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Post not found")

        affiliate_url = row["affiliate_url"]
        fallback_image_url = os.getenv("FALLBACK_IMAGE_URL", "").strip() or DEFAULT_REPO_IMAGE
        campaign = {
            "platform": "facebook",
            "product_name": row["title"],
            "post_body": row["content"],
            "image_url": row["image_url"] or fallback_image_url,
            "first_comment": (
                f"Check deal here: {affiliate_url}\n"
                "Affiliate link: we may earn a commission."
            ),
        }

        candidate_urls = []
        for u in [campaign["image_url"], fallback_image_url, DEFAULT_REPO_IMAGE]:
            if u and u not in candidate_urls:
                candidate_urls.append(u)

        fb_page_id = os.getenv("FB_PAGE_ID", "").strip()
        page_token = os.getenv("FB_PAGE_ACCESS_TOKEN", "").strip()

        image_bytes = None
        image_filename = "deal.jpg"

        async with httpx.AsyncClient(timeout=25.0, follow_redirects=True) as http_client:
            for url in candidate_urls:
                try:
                    resp = await http_client.get(url)
                    content_type = resp.headers.get("content-type", "").lower()
                    if (
                        resp.status_code == 200
                        and content_type.startswith("image/")
                        and resp.content
                    ):
                        image_bytes = resp.content
                        if "png" in content_type:
                            image_filename = "deal.png"
                        elif "webp" in content_type:
                            image_filename = "deal.webp"
                        else:
                            image_filename = "deal.jpg"
                        break
                except Exception as exc:
                    print(f"[FB PHOTO DEBUG] Failed fetching {url}: {exc}")

        print(
            f"[FB DEBUG] fb_page_id={fb_page_id!r} "
            f"has_token={bool(page_token)} "
            f"has_bytes={bool(image_bytes)} "
            f"urls={candidate_urls}"
        )

        if not fb_page_id or not page_token:
            result = {
                "status": "error",
                "post_id": post_id,
                "detail": "Missing FB_PAGE_ID or FB_PAGE_ACCESS_TOKEN",
            }
            conn.execute(
                "UPDATE posts SET status = ?, publish_result = ? WHERE id = ?",
                ("FAILED", str(result), post_id),
            )
            conn.commit()
            return result

        caption = f"{campaign['post_body']}\n\n{campaign['first_comment']}"

        async with httpx.AsyncClient(timeout=30.0) as http_client:
            if image_bytes:
                photo_resp = await http_client.post(
                    f"https://graph.facebook.com/v21.0/{fb_page_id}/photos",
                    data={"caption": caption, "access_token": page_token},
                    files={"source": (image_filename, image_bytes)},
                )
                try:
                    photo_data = photo_resp.json()
                except ValueError:
                    photo_data = {"raw": photo_resp.text}

                fb_post_id = photo_data.get("post_id") or photo_data.get("id")
                if photo_resp.status_code == 200 and fb_post_id:
                    result = {
                        "status": "published",
                        "post_id": post_id,
                        "fb_id": fb_post_id,
                    }
                    conn.execute(
                        "UPDATE posts SET status = ?, publish_result = ? WHERE id = ?",
                        ("PUBLISHED", str(result), post_id),
                    )
                    conn.commit()
                    return result

                print(f"[FB PHOTO WARNING] Upload failed: {photo_data}")

            feed_resp = await http_client.post(
                f"https://graph.facebook.com/v21.0/{fb_page_id}/feed",
                data={"message": caption, "access_token": page_token},
            )
            try:
                feed_data = feed_resp.json()
            except ValueError:
                feed_data = {"raw": feed_resp.text}

            fb_feed_id = feed_data.get("id")
            new_status = "PUBLISHED" if feed_resp.status_code == 200 and fb_feed_id else "FAILED"
            result = {
                "status": "published_text_fallback" if new_status == "PUBLISHED" else "error",
                "post_id": post_id,
                "fb_response": feed_data,
            }
            conn.execute(
                "UPDATE posts SET status = ?, publish_result = ? WHERE id = ?",
                (new_status, str(result), post_id),
            )
            conn.commit()
            return result
    finally:
        conn.close()


@app.get("/health")
def health():
    return {"status": "ok", "time": datetime.now(timezone.utc).isoformat()}


@app.get("/privacy", response_class=HTMLResponse)
def privacy_policy():
    return """
    <html>
    <head><meta name="viewport" content="width=device-width, initial-scale=1"><title>Privacy Policy - Best Deal</title></head>
    <body style="font-family:sans-serif;max-width:680px;margin:24px auto;padding:0 16px;line-height:1.6;">
        <h2>Privacy Policy for Best Deal</h2>
        <p>Best Deal publishes curated product deals and affiliate recommendations to our managed social media pages. We do not sell, rent, or share personal user data with third parties.</p>
        <p>Any access tokens or page identifiers used by this application are strictly used to publish authorized page posts and are stored securely as encrypted environment variables.</p>
    </body>
    </html>
    """


@app.get("/terms", response_class=HTMLResponse)
def terms_of_service():
    return """
    <html>
    <head><meta name="viewport" content="width=device-width, initial-scale=1"><title>Terms of Service - Best Deal</title></head>
    <body style="font-family:sans-serif;max-width:680px;margin:24px auto;padding:0 16px;line-height:1.6;">
        <h2>Terms of Service for Best Deal</h2>
        <p>Best Deal shares informational product highlights and affiliate links. Some links may earn a small commission at no extra cost to buyers. Product prices and availability are subject to change on merchant websites.</p>
    </body>
    </html>
    """


@app.get("/data-deletion", response_class=HTMLResponse)
def data_deletion():
    return """
    <html>
    <head><meta name="viewport" content="width=device-width, initial-scale=1"><title>User Data Deletion - Best Deal</title></head>
    <body style="font-family:sans-serif;max-width:680px;margin:24px auto;padding:0 16px;line-height:1.6;">
        <h2>User Data Deletion Instructions - Best Deal</h2>
        <p>Best Deal does not store personal profile data from visitors. If you have interacted with our app and would like any associated records removed, please follow these steps:</p>
        <ol>
            <li>Open your Facebook Settings &amp; Privacy &gt; Settings &gt; Apps and Websites.</li>
            <li>Locate <strong>Best Deal</strong> and select <strong>Remove</strong>.</li>
            <li>To request manual confirmation of deletion, contact us using the support email listed in our app details, and any associated records will be deleted within 48 hours.</li>
        </ol>
    </body>
    </html>
    """


@app.get("/cron/auto-publish")
async def cron_auto_publish(key: str = ""):
    """Called automatically by cron-job.org to generate and publish a deal."""
    if not CRON_SECRET or key != CRON_SECRET:
        return JSONResponse(status_code=403, content={"ok": False, "err": "bad_key"})

    try:
        deal = generate_deal_with_gemini()
        post_id = save_post(deal, status="APPROVED")
        result = await execute_publish(post_id)
        status = result.get("status") if isinstance(result, dict) else str(result)
        return JSONResponse(
            content={"ok": True, "id": post_id, "st": str(status)[:40]},
            headers={"Cache-Control": "no-store"},
        )
    except Exception as exc:
        return JSONResponse(
            status_code=500,
            content={"ok": False, "err": type(exc).__name__},
            headers={"Cache-Control": "no-store"},
        )


@app.get("/test-fb")
def test_fb():
    """Creates a sample test post in PENDING status for quick dashboard testing."""
    deal = {
        "title": "Test Deal Post",
        "content": (
            "Test deal post from Affiliate Engine!\n\n"
            "#Deals #SmartFinds"
        ),
        "affiliate_url": f"https://www.amazon.com/?tag={AFFILIATE_TAG}",
        "image_url": get_repo_image_url(get_todays_category()),
    }
    save_post(deal, status="PENDING")
    return RedirectResponse(url="/", status_code=303)


@app.post("/generate")
def manual_generate():
    deal = generate_deal_with_gemini()
    save_post(deal, status="PENDING")
    return RedirectResponse(url="/", status_code=303)


@app.post("/approve/{post_id}")
async def approve_post(post_id: int):
    await execute_publish(post_id)
    return RedirectResponse(url="/", status_code=303)


@app.post("/reject/{post_id}")
def reject_post(post_id: int):
    conn = get_db()
    conn.execute("UPDATE posts SET status = 'REJECTED' WHERE id = ?", (post_id,))
    conn.commit()
    conn.close()
    return RedirectResponse(url="/", status_code=303)


@app.get("/", response_class=HTMLResponse)
def dashboard():
    conn = get_db()
    rows = conn.execute("SELECT * FROM posts ORDER BY id DESC LIMIT 20").fetchall()
    conn.close()

    cards_html = ""
    for r in rows:
        img_html = (
            f'<img src="{r["image_url"]}" style="width:100%;max-height:260px;object-fit:cover;border-radius:8px;margin:8px 0;" />'
            if r["image_url"]
            else ""
        )
        cards_html += f"""
        <div style="border:1px solid #ddd;border-radius:10px;padding:14px;margin-bottom:14px;background:#fff;">
            <div style="display:flex;justify-content:space-between;align-items:center;">
                <strong>#{r['id']} — {r['title']}</strong>
                <span style="padding:3px 8px;border-radius:6px;background:#eef;font-size:12px;">{r['status']}</span>
            </div>
            {img_html}
            <pre style="white-space:pre-wrap;font-family:sans-serif;margin:10px 0;">{r['content']}</pre>
            <div style="font-size:12px;color:#555;margin-bottom:8px;">Result: {r['publish_result']}</div>
            <div style="display:flex;gap:8px;">
                <form method="post" action="/approve/{r['id']}">
                    <button type="submit" style="background:#16a34a;color:#fff;border:none;padding:8px 12px;border-radius:6px;">Approve & Publish</button>
                </form>
                <form method="post" action="/reject/{r['id']}">
                    <button type="submit" style="background:#dc2626;color:#fff;border:none;padding:8px 12px;border-radius:6px;">Reject</button>
                </form>
            </div>
        </div>
        """

    return f"""
    <html>
    <head>
        <meta name="viewport" content="width=device-width, initial-scale=1">
        <title>Affiliate Engine</title>
    </head>
    <body style="font-family:sans-serif;max-width:680px;margin:20px auto;padding:0 12px;background:#f6f7f9;">
        <h2>Affiliate Engine</h2>
        <div style="display:flex;gap:10px;margin-bottom:16px;">
            <form method="post" action="/generate">
                <button type="submit" style="background:#2563eb;color:#fff;border:none;padding:10px 14px;border-radius:8px;">+ Generate Deal</button>
            </form>
            <a href="/test-fb" style="background:#4b5563;color:#fff;text-decoration:none;padding:10px 14px;border-radius:8px;">+ Test Card</a>
        </div>
        {cards_html or "<p>No posts yet. Tap <strong>+ Generate Deal</strong> or trigger <code>/cron/auto-publish</code>.</p>"}
    </body>
    </html>
    """
