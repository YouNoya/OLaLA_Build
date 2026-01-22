import asyncio
import wikipedia
import sys
import os

# Add project root to path for imports
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.database import models
from app.database.database import SessionLocal, engine
from app.core.llm_client import llm_client
from app.core.utils import generate_uuidn7

# Init DB Tables just in case
models.Base.metadata.create_all(bind=engine)

CATEGORIES = [
    "비트코인", "이더리움", "블록체인", "암호화폐", 
    "인공지능", "딥러닝", "머신러닝", 
    "미국 대선", "대한민국 선거", 
    "기후 변화", "탄소 중립",
    "코로나19", "백신"
]

async def seed_database():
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
            
            # Generate embedding using Ollama
            print(f"    [EMBED] Generating embedding for: {title}")
            embedding = await llm_client.get_embedding(page.content[:1000])  # Use first 1000 chars
            
            if not embedding:
                print(f"    [WARN] Failed to generate embedding, skipping {title}")
                continue
            
            new_page = models.WikipediaPage(
                id=generate_uuidn7(),
                title=title,
                content=page.content,  # Full content
                url=page.url,
                embedding=embedding
            )
            db.add(new_page)
            db.commit()
            print(f"    [OK] Saved: {title} ({len(page.content)} chars, {len(embedding)}-dim embedding)")
            count += 1
            
        except Exception as e:
            print(f"    [ERROR] Failed {keyword}: {e}")
            db.rollback()
            
    db.close()
    print(f"\n✅ Seeding Completed! Added {count} new pages.")

if __name__ == "__main__":
    asyncio.run(seed_database())
