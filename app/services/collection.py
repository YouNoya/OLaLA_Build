import httpx
import wikipedia
import asyncio
import random
import json
import re
from typing import List, Dict, Any, Optional
from app.core.config import settings
from app.core.llm_client import llm_client


class CollectionService:
    """
    [Stage 2: 증거 수집 및 평가]
    
    구조화된 입력 스키마를 받아 다각적인 증거를 수집합니다.
    
    입력 스키마:
    {
        "request_id": str,
        "original_context": { title, source, timestamp, input_type },
        "extracted_claims": [ { id, text, wiki_baseline, verifiability, claim_type } ],
        "search_constraints": { language, search_depth },
        "full_text": str,
        "sentences": list[str]
    }
    """
    
    async def collect_evidence(self, structured_input: Dict[str, Any]) -> List[Dict]:
        """
        [Phase 2: 수집 및 평가]
        
        Args:
            structured_input: Stage 1에서 전달된 구조화된 데이터
            
        Returns:
            점수화된 증거 목록 (Top-5)
        """
        # 구조화된 입력에서 필요한 데이터 추출
        extracted_claims = structured_input.get("extracted_claims", [])
        full_text = structured_input.get("full_text", "")
        search_constraints = structured_input.get("search_constraints", {})
        original_context = structured_input.get("original_context", {})
        
        # 검색 깊이에 따른 쿼리 수 조정
        search_depth = search_constraints.get("search_depth", "medium")
        max_queries = {"high": 6, "medium": 4, "low": 3}.get(search_depth, 4)
        
        # 1. 쿼리 생성 (Claim + Baseline 활용)
        queries = await self._generate_queries_from_claims(
            extracted_claims, 
            full_text,
            original_context,
            max_queries
        )
        print(f"[Phase 2] Generated queries: {queries}")
        
        # 2. 비동기 검색 (Async Collection)
        search_tasks = []
        for query in queries:
            search_tasks.append(self._search_naver(query))
            search_tasks.append(self._search_wikipedia(query))
        
        raw_results_nested = await asyncio.gather(*search_tasks)
        
        # 결과 평탄화 (Flatten)
        candidates = []
        for result_set in raw_results_nested:
            if result_set:
                candidates.extend(result_set)
        
        # 중복 제거 (URL 기준)
        unique_candidates = {c['url']: c for c in candidates}.values()
        
        # 3. 관련성 평가 (EvidenceScorer) - Claim 정보 활용
        scored_evidence = await self._score_evidence_with_claims(
            extracted_claims,
            full_text,
            list(unique_candidates)
        )
        
        # 4. Top-K 필터링 (Score >= 3.0)
        valid_evidence = [e for e in scored_evidence if e['score'] >= 3.0]
        valid_evidence.sort(key=lambda x: x['score'], reverse=True)
        
        return valid_evidence[:5]
    
    async def collect_evidence_with_progress(
        self, 
        structured_input: Dict[str, Any],
        websocket = None
    ) -> tuple[List[Dict], List[str]]:
        """
        [Phase 2: 수집 및 평가] - WebSocket 진행 상황 전송 지원
        
        Args:
            structured_input: Stage 1에서 전달된 구조화된 데이터
            websocket: WebSocket 연결 (실시간 업데이트용)
            
        Returns:
            (점수화된 증거 목록, 생성된 쿼리 목록)
        """
        # 구조화된 입력에서 필요한 데이터 추출
        extracted_claims = structured_input.get("extracted_claims", [])
        full_text = structured_input.get("full_text", "")
        search_constraints = structured_input.get("search_constraints", {})
        original_context = structured_input.get("original_context", {})
        
        # 검색 깊이에 따른 쿼리 수 조정
        search_depth = search_constraints.get("search_depth", "medium")
        max_queries = {"high": 6, "medium": 4, "low": 3}.get(search_depth, 4)
        
        # 1. 쿼리 생성 (Claim + Baseline 활용)
        queries = await self._generate_queries_from_claims(
            extracted_claims, 
            full_text,
            original_context,
            max_queries
        )
        print(f"[Phase 2] Generated queries: {queries}")
        
        # Stage 2 완료: 쿼리 목록 WebSocket 전송
        if websocket:
            await websocket.send_json({
                "type": "progress",
                "stage": 2,
                "status": "completed",
                "result": {
                    "queries_count": len(queries),
                    "queries": queries[:6]
                }
            })
        
        # 2. 비동기 검색 (Async Collection)
        search_tasks = []
        for query in queries:
            search_tasks.append(self._search_naver(query))
            search_tasks.append(self._search_wikipedia(query))
        
        raw_results_nested = await asyncio.gather(*search_tasks)
        
        # 결과 평탄화 (Flatten)
        candidates = []
        for result_set in raw_results_nested:
            if result_set:
                candidates.extend(result_set)
        
        # 중복 제거 (URL 기준)
        unique_candidates = list({c['url']: c for c in candidates}.values())
        
        # Stage 4 진행: 증거 분석 시작 알림
        if websocket:
            await websocket.send_json({
                "type": "progress",
                "stage": 4,
                "name": "증거 분석",
                "status": "processing",
                "description": f"{len(unique_candidates)}개 증거의 관련성 점수 부여 중...",
                "icon": "⚖️"
            })
        
        # 3. 관련성 평가 (EvidenceScorer) - Claim 정보 활용
        scored_evidence = await self._score_evidence_with_claims(
            extracted_claims,
            full_text,
            unique_candidates
        )
        
        # Stage 4 완료: 증거 분석 결과 전송
        if websocket:
            scored_summary = []
            for e in scored_evidence[:5]:
                scored_summary.append({
                    "title": e.get("title", "")[:50],
                    "score": e.get("score", 0)
                })
            
            await websocket.send_json({
                "type": "progress",
                "stage": 4,
                "status": "completed",
                "result": {
                    "total_scored": len(scored_evidence),
                    "high_relevance": len([e for e in scored_evidence if e.get("score", 0) >= 4]),
                    "scored_evidence": scored_summary
                }
            })
        
        # 4. Top-K 필터링 (Score >= 3.0)
        valid_evidence = [e for e in scored_evidence if e['score'] >= 3.0]
        valid_evidence.sort(key=lambda x: x['score'], reverse=True)
        
        return valid_evidence[:5], queries
    
    async def _generate_queries_from_claims(
        self,
        claims: List[Dict],
        full_text: str,
        context: Dict,
        max_queries: int
    ) -> List[str]:
        """
        3.2 TT-Agent (QueryGen): Claim과 Baseline을 활용한 검색 쿼리 생성
        
        구조화된 Claim 정보를 활용하여 더 정확한 쿼리를 생성합니다.
        """
        # Claim 정보 포맷팅 (간결하게)
        claims_text = ""
        for claim in claims[:3]:  # 최대 3개 Claim 처리 (집중도 향상)
            claims_text += f"- {claim.get('text', '')}\n"
        
        # 원본 텍스트 요약 (짧게)
        original_summary = full_text[:300] if full_text else ""
        
        prompt = f"""### 역할 ###
당신은 팩트체크용 검색 쿼리 생성기입니다.

### 중요 규칙 (반드시 준수) ###
⚠️ 아래 입력 텍스트에 있는 내용만 기반으로 쿼리를 생성하세요.
⚠️ 입력에 없는 주제(vaccine, samsung 등)로 쿼리를 만들지 마세요.
⚠️ 생성된 모든 쿼리는 입력 텍스트의 검증을 위한 것이어야 합니다.

### 입력 텍스트 ###
{original_summary}

### 검증할 주장 ###
{claims_text if claims_text else "입력 텍스트 전체"}

### 쿼리 생성 지침 (매우 중요) ###
1. ⚠️ 반드시 '명사 중심의 키워드'로만 구성하세요. 서술어(~하다, ~이다)나 의문문(~인가?) 금지.
2. ⚠️ 조사(은/는/이/가/을/를)를 완벽하게 제거하세요.
3. ⚠️ 검색엔진(Google/Naver) 입력용으로 짧고 간결하게 작성하세요. (5단어 이내 권장)
4. 입력 테스트 검증용 쿼리만 생성하세요. (Hallucination 엄격 금지)

### 좋은 쿼리 vs 나쁜 쿼리 예시 ###
✅ [좋음] "비트코인 2024년 10만달러", "삼성전자 3분기 영업이익", "임영웅 콘서트 일정"
❌ [나쁨] "비트코인이 10만달러를 넘었나요?", "삼성전자 영업이익이 얼마인지 검색해줘", "진짜인지 확인해"

### 검증할 주장 ###
{claims_text if claims_text else "입력 텍스트 전체"}

### 출력 형식 (JSON 배열만) ###
무조건 아래 JSON 배열 형식만 출력하세요. 설명이나 서론/결론 절대 금지.
["키워드1 키워드2", "키워드3 키워드4"]
"""
        
        try:
            result = await llm_client.generate_response(
                model=None,
                system_prompt="You are a search query generator. Generate queries ONLY based on the provided input text. Do NOT create queries about topics not mentioned in the input.",
                user_content=prompt,
                json_mode=True
            )
            
            # 결과 파싱 및 검증
            queries = self._parse_and_validate_queries(result, full_text, max_queries)
            
            if queries:
                return queries
            
            # Fallback: 입력 텍스트에서 직접 쿼리 생성
            return self._fallback_queries(claims, full_text, max_queries)
            
        except Exception as e:
            print(f"QueryGen failed: {e}")
            return self._fallback_queries(claims, full_text, max_queries)
    
    def _parse_and_validate_queries(
        self, 
        result: Any, 
        full_text: str, 
        max_queries: int
    ) -> List[str]:
        """
        쿼리 파싱 및 Hallucination 필터링
        """
        queries = []
        
        if isinstance(result, list):
            queries = result
        elif isinstance(result, dict):
            if "response" in result:
                try:
                    queries = json.loads(result["response"])
                except:
                    pass
            
            for key in ["queries", "keywords", "result"]:
                if key in result and isinstance(result[key], list):
                    queries = result[key]
                    break
        
        if not queries:
            return []
        
        # Hallucination 필터링: 원본에 없는 주제의 쿼리 제거
        validated = []
        full_text_lower = full_text.lower()
        
        # 원본 텍스트에서 핵심 키워드 추출
        original_keywords = set(w.lower() for w in full_text.split() if len(w) > 2)
        
        for query in queries:
            if not isinstance(query, str) or len(query) < 3:
                continue
            
            query_words = [w.lower() for w in query.split() if len(w) > 2]
            
            # 쿼리의 키워드 중 최소 1개가 원본에 있어야 함
            match_count = sum(1 for w in query_words if w in full_text_lower or w in original_keywords)
            
            if match_count >= 1:
                validated.append(query)
        
        return validated[:max_queries]
    
    def _fallback_queries(
        self, 
        claims: List[Dict], 
        full_text: str,
        max_queries: int
    ) -> List[str]:
        """
        SLM 실패 시 기본 쿼리 생성
        """
        queries = []
        
        # 각 Claim에서 쿼리 생성
        for claim in claims[:max_queries]:
            text = claim.get("text", "")
            if text:
                # 30자 내외로 자르고 조사 제거
                query = text[:50]
                query = re.sub(r'[은는이가을를에서의로]', ' ', query)
                query = re.sub(r'\s+', ' ', query).strip()
                if query:
                    queries.append(query)
        
        # Claim이 부족하면 전체 텍스트에서 추출
        if len(queries) < 2:
            queries.append(full_text[:30])
        
        return queries[:max_queries]

    # ========== 기존 검색 메서드 (변경 없음) ==========
    
    async def _search_naver(self, query: str) -> List[Dict]:
        """
        4.1.1 네이버 뉴스 검색 API 호출
        """
        if not settings.NAVER_CLIENT_ID or not settings.NAVER_CLIENT_SECRET:
            return []

        url = "https://openapi.naver.com/v1/search/news.json"
        headers = {
            "X-Naver-Client-Id": settings.NAVER_CLIENT_ID,
            "X-Naver-Client-Secret": settings.NAVER_CLIENT_SECRET
        }
        params = {
            "query": query,
            "display": 5,
            "sort": "sim"
        }
        
        try:
            await asyncio.sleep(random.uniform(0.1, 0.3))
            
            async with httpx.AsyncClient() as client:
                response = await client.get(url, headers=headers, params=params, timeout=10.0)
                
                if response.status_code == 200:
                    data = response.json()
                    items = data.get("items", [])
                    results = []
                    
                    for item in items:
                        title = item.get('title', '').replace('<b>', '').replace('</b>', '').replace('&quot;', '"')
                        description = item.get('description', '').replace('<b>', '').replace('</b>', '').replace('&quot;', '"')
                        
                        results.append({
                            "source": "Naver News",
                            "title": title,
                            "snippet": description,
                            "url": item.get('link', '')
                        })
                    return results
                else:
                    print(f"Naver API Error: {response.status_code} {response.text}")
                    
        except Exception as e:
            print(f"Naver search error for '{query}': {e}")
            
        return []

    async def _search_wikipedia(self, query: str) -> List[Dict]:
        """
        Wikipedia 검색 (HNSW Vector Search)
        """
        loop = asyncio.get_running_loop()

        from app.database.database import SessionLocal
        from app.database.models import WikipediaPage
        from sqlalchemy import text

        try:
            query_vector = await llm_client.get_embedding(query)
            if not query_vector:
                print("Vector embedding failed.")
                return []

            def query_db():
                db = SessionLocal()
                try:
                    sql = text("""
                        SELECT title, content, url, (embedding <=> :vector) as distance
                        FROM wiki_pages
                        ORDER BY embedding <=> :vector
                        LIMIT :top_k
                    """)
                    
                    rows = db.execute(sql, {"vector": str(query_vector), "top_k": 3}).fetchall()
                    
                    return [{
                        "source": "Wikipedia (Vector)",
                        "title": row.title,
                        "snippet": row.content[:300] + "..." if row.content else "",
                        "url": row.url,
                    } for row in rows]
                finally:
                    db.close()

            db_results = await loop.run_in_executor(None, query_db)
            if db_results:
                return db_results

        except Exception as e:
            print(f"Wiki Vector search error: {e}")
            
        return []

    async def _score_evidence_with_claims(
        self, 
        claims: List[Dict],
        full_text: str,
        candidates: List[Dict]
    ) -> List[Dict]:
        """
        4.2 EvidenceScorer (SLM1): Claim 정보를 활용한 관련성 점수 산출
        """
        scored_candidates = []
        
        # Claim 요약 생성
        claims_summary = "\n".join([
            f"- {c.get('text', '')}" for c in claims[:3]
        ]) if claims else full_text[:200]
        
        for cand in candidates[:10]:
            prompt = f"""### 증거 관련성 평가 ###

## 검증 대상 주장 ##
{claims_summary}

## 수집된 증거 ##
제목: {cand.get('title', '')}
내용: {cand.get('snippet', '')}
출처: {cand.get('source', '')}

## 평가 기준 ##
0점: 전혀 관계없음
1점: 주제만 유사함
2점: 간접적 관련성
3점: 관련 있으나 결정적이지 않음
4점: 주장을 부분적으로 지지/반박
5점: 주장을 명확히 지지하거나 반박하는 핵심 근거

## 출력 ##
점수(숫자)만 출력하세요.
"""
            
            score = 0
            try:
                result_json = await llm_client.generate_response(
                    model=None,
                    system_prompt="You are an evidence scorer. Output only a number 0-5.",
                    user_content=prompt,
                    json_mode=False
                )
                
                # Mock 응답 처리
                if result_json.get("verification_result") == "verified":
                    score = 4.5
                elif "content" in result_json:
                    ans = str(result_json["content"]).strip()
                    match = re.search(r'\d+', ans)
                    if match:
                        score = min(float(match.group()), 5.0)
                elif "raw_content" in result_json:
                    ans = str(result_json["raw_content"]).strip()
                    match = re.search(r'\d+', ans)
                    if match:
                        score = min(float(match.group()), 5.0)
                
            except Exception as e:
                print(f"Scoring failed: {e}")
                
            cand['score'] = score
            scored_candidates.append(cand)
            
        return scored_candidates
    
    # ========== 레거시 호환성을 위한 래퍼 ==========
    
    async def collect_evidence_legacy(self, text: str) -> List[Dict]:
        """
        기존 인터페이스 호환을 위한 래퍼 메서드
        단순 텍스트 입력을 구조화된 형식으로 변환하여 처리
        """
        structured_input = {
            "request_id": None,
            "original_context": {
                "title": None,
                "source": None,
                "timestamp": None,
                "input_type": "text"
            },
            "extracted_claims": [{
                "id": 1,
                "text": text[:200],
                "wiki_baseline": "",
                "verifiability": "medium",
                "claim_type": "event"
            }],
            "search_constraints": {
                "language": "ko",
                "search_depth": "medium"
            },
            "full_text": text,
            "sentences": [text]
        }
        
        return await self.collect_evidence(structured_input)


collection_service = CollectionService()
