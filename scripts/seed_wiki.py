import asyncio
import wikipedia
import sys
import os

# Add project root to path for imports
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.database import models
from app.database.database import SessionLocal, engine

# Init DB Tables just in case
models.Base.metadata.create_all(bind=engine)

CATEGORIES = [
    "비트코인", "이더리움", "블록체인", "암호화폐", 
    "인공지능", "딥러닝", "머신러닝", 
    "미국 대선", "대한민국 선거", 
    "기후 변화", "탄소 중립",
    "코로나19", "백신"
]

def seed_database():
    print(f"🚀 Starting Wiki Seeding for {len(CATEGORIES)} keywords...")
    wikipedia.set_lang("ko")
    db = SessionLocal()
    
    count = 0
    for keyword in CATEGORIES:
        try:
            print(f" -> Searching: {keyword}")
            # Get Title
            results = wikipedia.search(keyword, results=1)
            if not results:
                print(f"    [SKIP] No results for {keyword}")
                continue
                
            title = results[0]
            
            # Check if exists
            exists = db.query(models.WikipediaPage).filter(models.WikipediaPage.title == title).first()
            if exists:
                print(f"    [SKIP] Already exists: {title}")
                continue
            
            # Get Content
            page = wikipedia.page(title)
            new_page = models.WikipediaPage(
                title=title,
                content=page.content, # Full content
                url=page.url
            )
            db.add(new_page)
            db.commit()
            print(f"    [OK] Saved: {title} ({len(page.content)} chars)")
            count += 1
            
        except Exception as e:
            print(f"    [ERROR] Failed {keyword}: {e}")
            db.rollback()
            
    db.close()
    print(f"\n✅ Seeding Completed! Added {count} new pages.")

if __name__ == "__main__":
    seed_database()
