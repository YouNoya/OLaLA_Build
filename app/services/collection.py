import httpx
import wikipedia
import asyncio
import random
import json
import re
from typing import List, Dict
from app.core.config import settings
from app.core.llm_client import llm_client # 임베딩 생성용



class CollectionService:
    async def collect_evidence(self, text: str) -> List[Dict]:
        """
        [Phase 2: 수집 및 평가]
        1. Query Generation (TT-Agent)
        2. Async Search (Google + Wiki)
        3. Evidence Scoring (SLM Cross-Encoder)
        """
        # 1. 쿼리 생성 (QueryGen)
        queries = await self._generate_queries(text)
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
        
        # 3. 관련성 평가 (EvidenceScorer)
        scored_evidence = await self._score_evidence(text, list(unique_candidates))
        
        # 4. Top-K 필터링 (Score >= 3.0)
        valid_evidence = [e for e in scored_evidence if e['score'] >= 3.0]
        # 점수 역순 정렬
        valid_evidence.sort(key=lambda x: x['score'], reverse=True)
        
        return valid_evidence[:5] # Top-5 반환

    async def _generate_queries(self, text: str) -> List[str]:
        """
        3.2 TT-Agent (QueryGen): 다양한 관점의 검색 쿼리 생성
        """
        prompt = f"""
        당신은 팩트체크를 위한 전문 검색 쿼리 생성기(Task Transformer Agent)입니다.
        주어진 텍스트의 사실 여부를 검증하기 위해 필요한 '다각적인 검색어' 3~5개를 생성하세요.
        
        텍스트: {text[:500]}
        
        생성 지침:
        1. 핵심 키워드 조합 (예: "비트코인 ETF 승인")
        2. 동의어 및 문맥 확장 (예: "SEC 가상화폐 규제 발표")
        3. 반박 가능성 고려 (예: "비트코인 ETF 승인 가짜뉴스", "SEC 해킹")
        
        출력 형식: JSON Array ["query1", "query2", "query3"] 형태로만 출력하세요.
        """
        
        # LLM Client 사용
        try:
            result = await llm_client.generate_response(
                model=None,  # Use default from settings.SLM_MODEL
                system_prompt="You are a search query generator.", 
                user_content=prompt, 
                json_mode=True
            )
            
            # 결과가 dict이고 'response' 키에 JSON string이 있거나, 
            # 혹은 이미 list일 수 있음 (LLMClient 구현에 따라 다름)
            # LLMClient 구현상: returns json.loads(content) or {"raw_content": ...}
            
            # 만약 result가 리스트라면 바로 반환
            if isinstance(result, list):
                return result
                
            # 만약 dict라면 (Ollama style)
            if isinstance(result, dict):
                # keywords 키에 담겨올 수도 있고, 그냥 리스트일 수도 있음
                # 프롬프트에서 JSON Array를 요구했으므로 확인 필요
                if "response" in result:
                    try:
                         return json.loads(result["response"])
                    except:
                        pass
                
                # 키워드 필드가 있는지 확인
                for key in ["queries", "keywords", "result"]:
                    if key in result and isinstance(result[key], list):
                        return result[key]
                        
            return [text[:30]] # Fallback
            
        except Exception as e:
            print(f"QueryGen failed: {e}")
            return [text[:30]]

    async def _search_naver(self, query: str) -> List[Dict]:
        """
        4.1.1 네이버 뉴스 검색 API 호출
        """
        if not settings.NAVER_CLIENT_ID or not settings.NAVER_CLIENT_SECRET:
            # print("Naver Search API Keys missing.")
            return []

        url = "https://openapi.naver.com/v1/search/news.json"
        headers = {
            "X-Naver-Client-Id": settings.NAVER_CLIENT_ID,
            "X-Naver-Client-Secret": settings.NAVER_CLIENT_SECRET
        }
        params = {
            "query": query,
            "display": 5,
            "sort": "sim" # 정확도순
        }
        
        try:
            # Rate Limiting
            await asyncio.sleep(random.uniform(0.1, 0.3))
            
            async with httpx.AsyncClient() as client:
                response = await client.get(url, headers=headers, params=params, timeout=10.0)
                
                if response.status_code == 200:
                    data = response.json()
                    items = data.get("items", [])
                    results = []
                    
                    for item in items:
                        # HTML 태그 제거 및 정제
                        title = item.get('title', '').replace('<b>', '').replace('</b>', '').replace('&quot;', '"')
                        description = item.get('description', '').replace('<b>', '').replace('</b>', '').replace('&quot;', '"')
                        
                        results.append({
                            "source": "Naver News",
                            "title": title,
                            "snippet": description,
                            "url": item.get('link', '') # originallink가 있으면 그것을 써도 됨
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
        results = []

        # Lazy imports
        from app.database.database import SessionLocal
        from app.database.models import WikipediaPage
        from sqlalchemy import text # SQL 실행용

        try:
            # 1. Query Embedding
            query_vector = await llm_client.get_embedding(query)
            if not query_vector:
                print("Vector embedding failed.")
                return []

            # 2. HNSW Search (Cosine Distance)
            def query_db():
                db = SessionLocal()
                try:
                    # <=> 연산자: Cosine Distance (pgvector)
                    # 거리(distance)가 가까울수록 유사함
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
                        # "score": 1 - row.distance # 필요 시 유사도 점수로 변환
                    } for row in rows]
                finally:
                    db.close()

            db_results = await loop.run_in_executor(None, query_db)
            if db_results:
                return db_results

        except Exception as e:
            print(f"Wiki Vector search error: {e}")
            
        return []

    async def _score_evidence(self, original_text: str, candidates: List[Dict]) -> List[Dict]:
        """
        4.2 EvidenceScorer (SLM1): 관련성 점수 (Relevance Score, 0~5) 산출
        """
        scored_candidates = []
        
        # 배치 처리가 이상적이지만, 여기선 개별 처리 (SLM 부하 고려)
        for cand in candidates[:10]:
            prompt = f"""
            [Evidence Scoring Task]
            다음 '주장'과 '증거 조각'의 관련성을 0점에서 5점 사이로 평가하세요.
            
            주장: {original_text[:200]}...
            증거: {cand['snippet']}
            
            평가 기준:
            0점: 전혀 관계없음
            3점: 주제는 같으나 검증에 결정적이지 않음
            5점: 주장을 명확히 지지하거나 반박하는 핵심 근거임
            
            출력 형식: 점수(숫자)만 출력하세요. 예: 4
            """
            
            score = 0
            try:
                # LLM Client 사용
                result_json = await llm_client.generate_response(
                    model=None,  # Use default from settings.SLM_MODEL
                    system_prompt="You are an evidence scorer. Valid scores: 0, 1, 2, 3, 4, 5.",
                    user_content=prompt,
                    json_mode=False
                )
                
                # Handling Mock Response
                if result_json.get("verification_result") == "verified":
                    # Mock Mode detected -> Force high score to allow pipeline to proceed
                    score = 4.5
                elif "content" in result_json:
                     ans = str(result_json["content"]).strip()
                     import re
                     # 숫자만 추출
                     match = re.search(r'\d+', ans)
                     if match:
                         score = float(match.group())
                
                # Fallback Parsing
                elif "raw_content" in result_json:
                     ans = str(result_json["raw_content"]).strip()
                     import re
                     match = re.search(r'\d+', ans)
                     if match:
                         score = float(match.group())
                
            except Exception as e:
                print(f"Scoring failed: {e}")
                
            cand['score'] = score
            scored_candidates.append(cand)
            
        return scored_candidates

collection_service = CollectionService()

