# 팩트체크 성능 최적화 가이드

## 현재 성능 문제

**총 소요 시간: 30-50초**
- SLM 호출: 14회 이상
- 각 호출당 2-5초 (CPU 기반)

---

## 🚀 최적화 방안

### 1️⃣ **GPU 사용** (가장 효과적, ~10배 빠름)

Ollama가 GPU를 사용하도록 설정:

```yaml
# docker-compose.yaml
services:
  ollama:
    image: ollama/ollama:latest
    deploy:
      resources:
        reservations:
          devices:
            - driver: nvidia
              count: all
              capabilities: [gpu]
```

**효과**: 30-50초 → **3-5초**

---

### 2️⃣ **더 작은 모델 사용** (중간 효과, ~3배 빠름)

`llama3` (4.7GB) 대신 더 작은 모델:

```bash
# Phi-3 Mini (3.8GB) - 더 빠름
docker-compose exec ollama ollama pull phi3

# Gemma 2B (1.7GB) - 훨씬 빠름
docker-compose exec ollama ollama pull gemma:2b
```

`.env` 수정:
```bash
SLM_MODEL=phi3  # 또는 gemma:2b
```

**효과**: 30-50초 → **10-15초**

---

### 3️⃣ **병렬 처리** (코드 수정 필요)

증거 점수 부여를 병렬로 처리:

```python
# collection.py - _score_evidence 메서드
async def _score_evidence(self, original_text: str, candidates: List[Dict]) -> List[Dict]:
    # 현재: 순차 처리
    for cand in candidates:
        score = await llm_client.generate_response(...)
    
    # 최적화: 병렬 처리
    tasks = [
        llm_client.generate_response(...) 
        for cand in candidates
    ]
    scores = await asyncio.gather(*tasks)
```

**효과**: 증거 점수 부여 시간 ~70% 감소

---

### 4️⃣ **캐싱** (반복 쿼리에 효과적)

동일한 쿼리에 대해 결과 캐싱:

```python
from functools import lru_cache

@lru_cache(maxsize=100)
async def cached_generate(prompt: str, model: str):
    return await llm_client.generate_response(prompt, model)
```

**효과**: 반복 쿼리 시 즉시 응답

---

### 5️⃣ **증거 개수 제한** (즉시 적용 가능)

`.env` 수정:
```bash
MAX_EVIDENCE_COUNT=5  # 기본 10개 → 5개로 감소
```

`collection.py`:
```python
# 증거 점수 부여 대상 제한
for cand in candidates[:5]:  # 10개 → 5개
    ...
```

**효과**: 30-50초 → **20-30초**

---

### 6️⃣ **UI 개선** (사용자 경험 향상)

진행 상황을 더 상세하게 표시:

```javascript
// index.html - 진행 단계별 메시지
const steps = [
    "전처리 중...",
    "검색 쿼리 생성 중...",
    "뉴스 및 Wikipedia 검색 중...",
    "증거 분석 중... (1/10)",
    "최종 판단 중..."
];
```

**효과**: 체감 대기 시간 감소

---

## 📊 최적화 효과 비교

| 방법 | 소요 시간 | 난이도 | 추천도 |
|------|-----------|--------|--------|
| **GPU 사용** | 3-5초 | 중 | ⭐⭐⭐⭐⭐ |
| **작은 모델** | 10-15초 | 하 | ⭐⭐⭐⭐ |
| **병렬 처리** | 15-25초 | 중 | ⭐⭐⭐⭐ |
| **증거 제한** | 20-30초 | 하 | ⭐⭐⭐ |
| **캐싱** | 즉시 (반복 시) | 중 | ⭐⭐⭐ |
| **UI 개선** | 변화 없음 | 하 | ⭐⭐ |

---

## 🎯 추천 조합

### 즉시 적용 가능 (코드 수정 없음)
```bash
# 1. 작은 모델로 변경
docker-compose exec ollama ollama pull phi3
# .env에서 SLM_MODEL=phi3

# 2. 증거 개수 제한
# collection.py에서 candidates[:5]
```

**예상 효과**: 30-50초 → **10-15초**

### GPU 사용 가능 시 (최고 성능)
```yaml
# docker-compose.yaml에 GPU 설정 추가
```

**예상 효과**: 30-50초 → **3-5초**

---

## 🔍 현재 병목 지점 확인

로그에서 각 단계별 시간 측정:

```bash
docker-compose logs backend | grep "Stage"
```

출력 예시:
```
[request_id] Stage 1: Preprocessing... (1.2s)
[request_id] Stage 2-5: Collecting Evidence... (18.5s)  ← 병목!
[request_id] Stage 6-10: Analyzing & Judging... (25.3s) ← 병목!
```

어떤 최적화 방법을 적용해볼까요?
