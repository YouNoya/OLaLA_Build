# PostgreSQL 데이터베이스 구조 및 RAG 설명

## 1. PostgreSQL DB에 저장되는 데이터

### 📊 테이블 구조

#### 1️⃣ **`wiki_pages`** - Wikipedia RAG 데이터
```sql
CREATE TABLE wiki_pages (
    id VARCHAR PRIMARY KEY,              -- UUID v7
    title VARCHAR,                       -- 위키피디아 페이지 제목
    content TEXT,                        -- 전체 텍스트 내용
    url VARCHAR,                         -- 위키피디아 URL
    embedding vector(768),               -- 768차원 임베딩 벡터 (Ollama nomic-embed-text)
    last_updated TIMESTAMP WITH TIME ZONE
);
```
**용도**: 팩트체크 시 관련 Wikipedia 문서를 벡터 검색으로 찾기 위한 RAG 데이터베이스

---

#### 2️⃣ **`processing_jobs`** - 팩트체크 요청 및 결과
```sql
CREATE TABLE processing_jobs (
    id VARCHAR PRIMARY KEY,              -- request_id (UUID v7)
    status VARCHAR,                      -- 'processing', 'completed', 'failed'
    result TEXT,                         -- 최종 결과 JSON (문자열로 저장)
    created_at TIMESTAMP WITH TIME ZONE,
    updated_at TIMESTAMP WITH TIME ZONE
);
```
**용도**: 웹 UI에서 제출한 팩트체크 요청의 상태 및 결과 저장

---

#### 3️⃣ **`logs`** - 시스템 로그
```sql
CREATE TABLE logs (
    id VARCHAR PRIMARY KEY,
    timestamp TIMESTAMP WITH TIME ZONE,
    action VARCHAR,
    details TEXT
);
```
**용도**: 시스템 동작 로그 기록

---

#### 4️⃣ **`news_embeddings`** - 뉴스 임베딩 (현재 미사용)
```sql
CREATE TABLE news_embeddings (
    id VARCHAR PRIMARY KEY,
    news_url VARCHAR,
    embedding vector(768),
    created_at TIMESTAMP WITH TIME ZONE
);
```
**용도**: 향후 뉴스 기사 벡터 검색용 (현재는 Naver API 직접 사용)

---

#### 5️⃣ **`audit_logs`** - 감사 로그
```sql
CREATE TABLE audit_logs (
    request_id UUID PRIMARY KEY,
    final_label TEXT,                    -- 'TRUE', 'FALSE', 'UNVERIFIED'
    confidence_score DOUBLE PRECISION,
    analysis_path JSONB,                 -- 분석 과정 메타데이터
    created_at TIMESTAMP WITH TIME ZONE
);
```
**용도**: 팩트체크 결과 감사 추적

---

## 2. Wikipedia API를 임베딩 없이 사용한다는 의미

### 현재 구조 (RAG with Embedding)
```
사용자 쿼리 → 임베딩 생성 → 벡터 검색 → 유사한 Wikipedia 문서 반환
```

### 임베딩 없이 사용 (키워드 검색)
```
사용자 쿼리 → Wikipedia API 키워드 검색 → 관련 문서 반환
```

**차이점:**
- **RAG (임베딩 사용)**: 의미적 유사도 기반 검색 (예: "BTC"와 "비트코인"을 같은 것으로 인식)
- **키워드 검색**: 단순 텍스트 매칭 (정확한 키워드만 검색)

**예시:**
- 쿼리: "암호화폐 가격 급등"
- RAG: "비트코인", "이더리움", "가상자산" 관련 문서 모두 찾음 ✅
- 키워드: "암호화폐"가 정확히 포함된 문서만 찾음 ❌

---

## 3. RAG 필수 요구사항 해결 방안

RAG가 반드시 필요하다면, **Ollama 네트워크 문제를 우회**하는 방법을 사용해야 합니다.

### 🔧 해결책: Ollama를 Docker Compose에 추가

`docker-compose.yaml`에 Ollama 컨테이너를 추가하여 네트워크 문제를 완전히 해결합니다.

```yaml
services:
  ollama:
    image: ollama/ollama:latest
    ports:
      - "11434:11434"
    volumes:
      - ollama_data:/root/.ollama
    environment:
      - OLLAMA_HOST=0.0.0.0:11434

  backend:
    depends_on:
      - ollama
    environment:
      - SLM_ENGINE_URL=http://ollama:11434/api/generate

volumes:
  ollama_data:
```

이렇게 하면:
- ✅ Ollama가 Docker 네트워크 내부에서 실행
- ✅ `backend` 컨테이너가 `http://ollama:11434`로 직접 접근
- ✅ 네트워크 설정 문제 완전 해결

**이 방법으로 진행할까요?**
