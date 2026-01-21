-- 1. 벡터 확장 기능 활성화
CREATE EXTENSION IF NOT EXISTS vector;

-- 2. 뉴스 근거 데이터 테이블 생성
CREATE TABLE IF NOT EXISTS news_embeddings (
    id UUID PRIMARY KEY,
    content TEXT NOT NULL,
    source_url TEXT,
    embedding vector(1536) -- OpenAI 또는 특정 모델 차원에 맞춤
);

-- HNSW 인덱스 생성 (초고속 유사도 검색용)
CREATE INDEX ON news_embeddings USING hnsw (embedding vector_cosine_ops)
WITH (m = 16, ef_construction = 64);

-- 3. 불변 감사 로그 테이블 (Stage 4)
CREATE TABLE IF NOT EXISTS audit_logs (
    request_id UUID PRIMARY KEY,
    final_label TEXT NOT NULL,
    confidence_score FLOAT,
    analysis_path JSONB, -- CoT 추론 과정 저장
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);