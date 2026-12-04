import sqlite3
from datetime import datetime, timedelta
from typing import List, Dict, Optional

DB_PATH = "affiliate_engine.db"

def init_db():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    
    # Products discovered from affiliate networks
    c.execute('''
        CREATE TABLE IF NOT EXISTS products (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            external_id TEXT UNIQUE,
            category TEXT, -- 'saas' or 'physical'
            name TEXT,
            description TEXT,
            price TEXT,
            commission_info TEXT,
            affiliate_url TEXT,
            image_url TEXT,
            score REAL,
            discovered_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    # Generated social media campaigns awaiting approval or published
    c.execute('''
        CREATE TABLE IF NOT EXISTS campaigns (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            product_id INTEGER,
            platform TEXT, -- 'linkedin', 'facebook', 'instagram', 'youtube'
            hook TEXT,
            post_body TEXT,
            first_comment TEXT, -- Holds the affiliate link to protect algorithm reach
            media_path TEXT,
            status TEXT DEFAULT 'PENDING', -- 'PENDING', 'APPROVED', 'PUBLISHED', 'REJECTED'
            scheduled_for TIMESTAMP,
            published_at TIMESTAMP,
            FOREIGN KEY(product_id) REFERENCES products(id)
        )
    ''')
    conn.commit()
    conn.close()

def product_recently_promoted(external_id: str, days: int = 90) -> bool:
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    cutoff = (datetime.utcnow() - timedelta(days=days)).isoformat()
    c.execute(
        "SELECT id FROM products WHERE external_id = ? AND discovered_at > ?",
        (external_id, cutoff)
    )
    exists = c.fetchone() is not None
    conn.close()
    return exists

def save_product(data: Dict) -> Optional[int]:
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    try:
        c.execute('''
            INSERT INTO products (external_id, category, name, description, price, commission_info, affiliate_url, image_url, score)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (
            data['external_id'], data['category'], data['name'], data['description'],
            data['price'], data['commission_info'], data['affiliate_url'],
            data['image_url'], data['score']
        ))
        product_id = c.lastrowid
        conn.commit()
        return product_id
    except sqlite3.IntegrityError:
        return None
    finally:
        conn.close()

def save_campaign(data: Dict):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute('''
        INSERT INTO campaigns (product_id, platform, hook, post_body, first_comment, media_path, scheduled_for)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    ''', (
        data['product_id'], data['platform'], data['hook'],
        data['post_body'], data['first_comment'], data['media_path'],
        data['scheduled_for']
    ))
    conn.commit()
    conn.close()

def get_campaigns(status: str = "PENDING") -> List[Dict]:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    c = conn.cursor()
    c.execute('''
        SELECT c.*, p.name as product_name, p.category, p.commission_info, p.affiliate_url
        FROM campaigns c
        JOIN products p ON c.product_id = p.id
        WHERE c.status = ?
        ORDER BY c.scheduled_for ASC
    ''', (status,))
    rows = [dict(r) for r in c.fetchall()]
    conn.close()
    return rows

def update_campaign_status(campaign_id: int, status: str, post_body: Optional[str] = None):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    if post_body is not None:
        c.execute("UPDATE campaigns SET status = ?, post_body = ? WHERE id = ?", (status, post_body, campaign_id))
    else:
        c.execute("UPDATE campaigns SET status = ? WHERE id = ?", (status, campaign_id))
    conn.commit()
    conn.close()
