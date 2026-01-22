#!/usr/bin/env python3
"""
Database Migration Script: Update wiki_pages embedding dimension
Changes: 1536 → 768 dimensions (OpenAI → Ollama nomic-embed-text)
"""
import os
import sys
from pathlib import Path

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from sqlalchemy import text
from app.database.database import SessionLocal, engine
from app.database.models import Base

def migrate_embeddings():
    """
    Drop and recreate wiki_pages table with new embedding dimension
    """
    print("🔄 Starting database migration...")
    
    db = SessionLocal()
    
    try:
        # 1. Drop existing wiki_pages table
        print("📦 Dropping existing wiki_pages table...")
        db.execute(text("DROP TABLE IF EXISTS wiki_pages CASCADE;"))
        db.commit()
        print("✓ Table dropped")
        
        # 2. Recreate table with new schema (768 dimensions)
        print("🏗️  Creating new wiki_pages table with 768-dim embeddings...")
        db.execute(text("""
            CREATE TABLE wiki_pages (
                id VARCHAR PRIMARY KEY,
                title VARCHAR,
                content TEXT,
                url VARCHAR,
                embedding vector(768),
                last_updated TIMESTAMP WITH TIME ZONE DEFAULT NOW()
            );
        """))
        db.commit()
        print("✓ Table created")
        
        # 3. Create HNSW index for fast vector search
        print("📊 Creating HNSW index...")
        db.execute(text("""
            CREATE INDEX wiki_embedding_idx ON wiki_pages 
            USING hnsw (embedding vector_cosine_ops);
        """))
        db.commit()
        print("✓ Index created")
        
        print("\n✅ Migration completed successfully!")
        print("⚠️  Note: wiki_pages table is now empty. Run seed_wiki.py to populate it.")
        
    except Exception as e:
        print(f"\n❌ Migration failed: {e}")
        db.rollback()
        raise
    finally:
        db.close()

if __name__ == "__main__":
    print("=" * 60)
    print("Wikipedia Embedding Migration")
    print("=" * 60)
    
    response = input("\n⚠️  This will DELETE all existing Wikipedia data. Continue? (yes/no): ")
    
    if response.lower() == "yes":
        migrate_embeddings()
    else:
        print("❌ Migration cancelled")
