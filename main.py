import os
import sqlite3
from contextlib import asynccontextmanager
from dotenv import load_dotenv
from fastapi import FastAPI, Form
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from apscheduler.schedulers.asyncio import AsyncIOScheduler

from database import init_db, save_campaign, get_campaigns, update_campaign_status, DB_PATH
from fetcher import discover_new_opportunities
from generator import generate_platform_campaigns
from publisher import publish_to_social

load_dotenv()
scheduler = AsyncIOScheduler()

async def run_discovery_and_generation_pipeline():
    """Automated weekly/monthly job: finds products -> drafts compliant posts."""
    print("Running scheduled affiliate discovery pipeline...")
    new_product_ids = await discover_new_opportunities()
    
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    c = conn.cursor()
    
    for idx, pid in enumerate(new_product_ids):
        c.execute("SELECT * FROM products WHERE id = ?", (pid,))
        product = dict(c.fetchone())
        campaigns = generate_platform_campaigns(product, day_offset=(idx * 2) + 1)
        for camp in campaigns:
            save_campaign(camp)
            
    conn.close()
    print(f"Pipeline finished. Generated drafts for {len(new_product_ids)} new products.")

@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    interval_days = int(os.getenv("FETCH_INTERVAL_DAYS", 7))
    scheduler.add_job(run_discovery_and_generation_pipeline, "interval", days=interval_days)
    scheduler.start()
    yield
    scheduler.shutdown()

app = FastAPI(title="Affiliate Auto-Marketer", lifespan=lifespan)
os.makedirs("static", exist_ok=True)
app.mount("/static", StaticFiles(directory="static"), name="static")

@app.get("/", response_class=HTMLResponse)
async def dashboard():
    pending = get_campaigns("PENDING")
    approved = get_campaigns("APPROVED")
    
    cards_html = ""
    for item in pending:
        cards_html += f"""
        <div style="background:#1e293b; border-radius:12px; padding:16px; margin-bottom:16px; border:1px solid #334155;">
            <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:8px;">
                <span style="background:#38bdf8; color:#0f172a; padding:4px 10px; border-radius:6px; font-weight:bold; font-size:12px;">
                    {item['platform'].upper()} • {item['category'].upper()}
                </span>
                <span style="color:#4ade80; font-size:13px;">{item['commission_info']}</span>
            </div>
            <h3 style="margin:6px 0; color:#f8fafc;">{item['product_name']}</h3>
            <img src="/{item['media_path']}" style="width:100%; max-width:320px; border-radius:8px; margin:10px 0;" />
            <form action="/approve/{item['id']}" method="post">
                <label style="font-size:12px; color:#94a3b8;">Post Copy (Editable):</label>
                <textarea name="post_body" rows="5" style="width:100%; background:#0f172a; color:#f1f5f9; border:1px solid #475569; border-radius:8px; padding:10px; margin:6px 0;">{item['post_body']}</textarea>
                <div style="background:#0f172a; padding:8px; border-radius:6px; font-size:12px; color:#cbd5e1; margin-bottom:12px;">
                    <strong>First Comment (Link + Disclosure):</strong><br>{item['first_comment']}
                </div>
                <div style="display:flex; gap:10px;">
                    <button type="submit" style="flex:1; background:#22c55e; color:#052e16; font-weight:bold; border:none; padding:12px; border-radius:8px; cursor:pointer;">
                        Approve & Publish
                    </button>
                    <button type="submit" formaction="/reject/{item['id']}" style="background:#ef4444; color:white; border:none; padding:12px 16px; border-radius:8px; cursor:pointer;">
                        Reject
                    </button>
                </div>
            </form>
        </div>
        """

    return f"""
    <!DOCTYPE html>
    <html>
    <head>
        <meta name="viewport" content="width=device-width, initial-scale=1">
        <title>Affiliate Growth Engine</title>
    </head>
    <body style="font-family:system-ui,sans-serif; background:#0f172a; color:#f8fafc; max-width:680px; margin:0 auto; padding:16px;">
        <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:20px;">
            <div>
                <h2 style="margin:0;">Affiliate Growth Engine</h2>
                <p style="margin:4px 0 0; color:#94a3b8; font-size:14px;">Pending Review: {len(pending)} | Published: {len(approved)}</p>
            </div>
            <form action="/run-now" method="post">
                <button type="submit" style="background:#6366f1; color:white; border:none; padding:10px 14px; border-radius:8px; font-weight:bold; cursor:pointer;">
                    Scan New Deals Now
                </button>
            </form>
        </div>
        {cards_html if cards_html else '<p style="color:#94a3b8; text-align:center; padding:40px 0;">No pending drafts. Tap "Scan New Deals Now" to fetch opportunities.</p>'}
    </body>
    </html>
    """

@app.post("/run-now")
async def trigger_scan():
    await run_discovery_and_generation_pipeline()
    return RedirectResponse(url="/", status_code=303)

@app.post("/approve/{campaign_id}")
async def approve_and_publish(campaign_id: int, post_body: str = Form(...)):
    update_campaign_status(campaign_id, "APPROVED", post_body)
    
    # Fetch updated campaign to publish immediately
    approved_list = get_campaigns("APPROVED")
    target = next((c for c in approved_list if c["id"] == campaign_id), None)
    if target:
        success = await publish_to_social(target)
        if success:
            update_campaign_status(campaign_id, "PUBLISHED")
            
    return RedirectResponse(url="/", status_code=303)

@app.post("/reject/{campaign_id}")
async def reject_campaign(campaign_id: int):
    update_campaign_status(campaign_id, "REJECTED")
    return RedirectResponse(url="/", status_code=303)
