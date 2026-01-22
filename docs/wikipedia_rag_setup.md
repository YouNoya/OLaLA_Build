# Wikipedia RAG 설정 가이드

## 🎯 목표
Ollama의 `nomic-embed-text` 모델을 사용하여 Wikipedia RAG 기능을 활성화합니다.

## 📋 사전 요구사항

### 1. Ollama 서버 실행 확인
```bash
# Ollama 프로세스 확인
ps aux | grep ollama

# 실행되지 않았다면
ollama serve
```

### 2. 임베딩 모델 설치
```bash
# nomic-embed-text 모델 다운로드 (약 274MB)
ollama pull nomic-embed-text

# 설치 확인
ollama list
```

예상 출력:
```
NAME                    ID              SIZE    MODIFIED
nomic-embed-text:latest 0a109f422b47    274 MB  2 minutes ago
llama3:latest           ...             ...     ...
gemma:latest            ...             ...     ...
```

## 🚀 실행 단계

### Step 1: Docker 컨테이너 시작
```bash
cd /home/user/OLaLA_Project
docker-compose up -d
```

### Step 2: 데이터베이스 마이그레이션
```bash
# Python3 사용
python3 scripts/migrate_embeddings.py
```

프롬프트가 나타나면 **`yes`** 입력:
```
⚠️  This will DELETE all existing Wikipedia data. Continue? (yes/no): yes
```

예상 출력:
```
============================================================
Wikipedia Embedding Migration
============================================================

🔄 Starting database migration...
📦 Dropping existing wiki_pages table...
✓ Table dropped
🏗️  Creating new wiki_pages table with 768-dim embeddings...
✓ Table created
📊 Creating HNSW index...
✓ Index created

✅ Migration completed successfully!
⚠️  Note: wiki_pages table is now empty. Run seed_wiki.py to populate it.
```

### Step 3: Wikipedia 데이터 수집
```bash
# Ollama 연결 테스트
curl http://172.17.0.1:11434/api/embeddings -d '{
  "model": "nomic-embed-text",
  "prompt": "테스트"
}'

# 시딩 실행
python3 scripts/seed_wiki.py
```

예상 출력:
```
🚀 Starting Wiki Seeding for 13 keywords...
 -> Searching: 비트코인
    [EMBED] Generating embedding for: 비트코인
✓ Generated 768-dim embedding for: 비트코인은 2008년 사토시 나카모토가...
    [OK] Saved: 비트코인 (15234 chars, 768-dim embedding)
 -> Searching: 이더리움
    [EMBED] Generating embedding for: 이더리움
✓ Generated 768-dim embedding for: 이더리움은 비탈릭 부테린이...
    [OK] Saved: 이더리움 (12456 chars, 768-dim embedding)
...
✅ Seeding Completed! Added 13 new pages.
```

### Step 4: 검증
```bash
# PostgreSQL 접속
docker-compose exec db psql -U postgres -d olala_db

# 데이터 확인
SELECT COUNT(*) FROM wiki_pages;
-- 결과: 13 (또는 그 이상)

# 임베딩 차원 확인
\d wiki_pages
-- embedding | vector(768) 확인

# 샘플 데이터 조회
SELECT title, LENGTH(content), array_length(embedding, 1) as embedding_dim 
FROM wiki_pages 
LIMIT 3;

\q
```

### Step 5: 웹 UI 테스트
```bash
# 브라우저에서 접속
http://localhost:8000
```

팩트체크 입력 예시:
```
비트코인은 2024년에 10만 달러를 돌파했다
```

결과에서 **Wikipedia 증거** 확인:
- `source: "Wikipedia (Vector)"`
- 관련 위키피디아 페이지 내용 포함

## ⚠️ 문제 해결

### Ollama 연결 실패
```
⚠ Embedding generation failed: Connection refused
```
**해결**:
```bash
# 호스트에서 Ollama 서버 실행
ollama serve

# 다른 터미널에서 확인
curl http://172.17.0.1:11434/api/tags
```

### 모델 없음 에러
```
⚠ Embedding API error: 404 - model 'nomic-embed-text' not found
```
**해결**:
```bash
ollama pull nomic-embed-text
```

### Docker 네트워크 문제
```
⚠ Embedding generation failed: Cannot connect to host
```
**해결**:
```bash
# Docker 호스트 IP 확인
ip addr show docker0

# .env 파일에서 SLM_ENGINE_URL 수정
SLM_ENGINE_URL=http://172.17.0.1:11434/api/generate
```

## 📊 성능 참고

- **임베딩 생성 속도**: ~0.5초/페이지 (CPU 기준)
- **벡터 검색 속도**: ~10ms (HNSW 인덱스 사용)
- **디스크 사용량**: ~50MB (13개 페이지 + 임베딩)

## 🎉 완료!

이제 Wikipedia RAG 기능이 활성화되었습니다. 팩트체크 요청 시 Naver News와 함께 Wikipedia 데이터도 증거로 활용됩니다!
