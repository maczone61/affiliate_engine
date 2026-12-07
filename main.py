import os
import sqlite3
from datetime import datetime
from typing import Optional

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from google import genai

from publisher import publish_post

app = FastAPI(title="Affiliate Engine")

DB_PATH = os.getenv("DB_PATH", "affiliate_engine.db")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
CRON_SECRET = os.getenv("CRON_SECRET", "changeme123")
AFFILIATE_TAG = os.getenv("AFFILIATE_TAG", "bestdeal-20")
NICHE_TOPIC = os.getenv(
    "NICHE_TOPIC",
    "trending budget tech gadgets and home essentials under $50"
)

client = genai.Client(api_key=GEMINI_API_KEY) if GEMINI_API_KEY else None


def get_db():
    conn = sqlite3.connect(DB_PATH)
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


@app.on_event("startup")
def startup_event():
    init_db()


def generate_deal_with_gemini() -> dict:
    """Generates a ready-to-publish Facebook deal post using Gemini."""
    fallback = {
        "title": "Top Daily Tech & Home Value Pick",
        "content": (
            "Looking for a smart everyday upgrade without overspending? "
            "Check out today's top-rated value pick that saves time and money.\n\n"
            f"Grab the deal here: https://www.amazon.com/s?k=best+tech+deals&tag={AFFILIATE_TAG}\n\n"
            "#BestDeals #SmartShopping #DailyFinds #TechDeals"
        ),
        "affiliate_url": f"https://www.amazon.com/s?k=best+tech+deals&tag={AFFILIATE_TAG}",
        "image_url": "",
    }

    if not client:
        return fallback

    prompt = (
        f"Write an engaging, high-converting Facebook Page post about a specific, popular product category in: {NICHE_TOPIC}. "
        "Keep it under 120 words, include 2-3 clear bullet benefits, a strong call to action, and 3-4 hashtags. "
        "Do not use markdown bolding (**). Include this exact link placeholder on its own line: {{LINK}}"
    )

    try:
        response = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=prompt,
        )
        text = (response.text or "").strip()
        if not text:
            return fallback

        search_query = NICHE_TOPIC.replace(" ", "+")
        link = f"https://www.amazon.com/s?k={search_query}&tag={AFFILIATE_TAG}"
        final_text = text.replace("{{LINK}}", link) if "{{LINK}}" in text else f"{text}\n\nCheck price here: {link}"

        first_line = final_text.splitlines()[0][:60]
        return {
            "title": first_line or "Automated Deal Post",
            "content": final_text,
            "affiliate_url": link,
            "image_url": "",
        }
    except Exception as e:
        fallback["content"] += f"\n(Fallback used: {e})"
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
            datetime.utcnow().isoformat(),
        ),
    )
    post_id = cur.lastrowid
    conn.commit()
    conn.close()
    return post_id


def execute_publish(post_id: int) -> dict:
    conn = get_db()
    row = conn.execute("SELECT * FROM posts WHERE id = ?", (post_id,)).fetchone()
    if not row:
        conn.close()
        raise HTTPException(status_code=404, detail="Post not found")

    result = publish_post(
        message=row["content"],
        link=row["affiliate_url"],
        image_url=row["image_url"] or None,
    )

    new_status = "PUBLISHED" if result.get("success") else "FAILED"
    conn.execute(
        "UPDATE posts SET status = ?, publish_result = ? WHERE id = ?",
        (new_status, str(result), post_id),
    )
    conn.commit()
    conn.close()
    return {"post_id": post_id, "status": new_status, "result": result}


@app.get("/health")
def health():
    return {"status": "ok", "time": datetime.utcnow().isoformat()}


@app.get("/cron/auto-publish")
def cron_auto_publish(key: str = ""):
    """Called automatically by cron-job.org to generate and publish a deal."""
    if not CRON_SECRET or key != CRON_SECRET:
        raise HTTPException(status_code=403, detail="Invalid cron key")

    deal = generate_deal_with_gemini()
    post_id = save_post(deal, status="APPROVED")
    outcome = execute_publish(post_id)
    return outcome


@app.get("/test-fb")
def test_fb():
    """Creates a sample test post in PENDING status for quick dashboard testing."""
    deal = {
        "title": "Test Deal Post",
        "content": (
            "Test deal post from Affiliate Engine!\n\n"
            f"Check out today's top finds: https://www.amazon.com/?tag={AFFILIATE_TAG}\n\n"
            "#Deals #SmartFinds"
        ),
        "affiliate_url": f"https://www.amazon.com/?tag={AFFILIATE_TAG}",
        "image_url": "",
    }
    save_post(deal, status="PENDING")
    return RedirectResponse(url="/", status_code=303)


@app.post("/generate")
def manual_generate():
    deal = generate_deal_with_gemini()
    save_post(deal, status="PENDING")
    return RedirectResponse(url="/", status_code=303)


@app.post("/approve/{post_id}")
def approve_post(post_id: int):
    execute_publish(post_id)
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
        cards_html += f"""
        <div style="border:1px solid #ddd;border-radius:10px;padding:14px;margin-bottom:14px;background:#fff;">
            <div style="display:flex;justify-content:space-between;align-items:center;">
                <strong>#{r['id']} — {r['title']}</strong>
                <span style="padding:3px 8px;border-radius:6px;background:#eef;font-size:12px;">{r['status']}</span>
            </div>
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
