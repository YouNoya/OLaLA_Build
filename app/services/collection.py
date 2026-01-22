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

    async def _fetch_full_article(self, url: str) -> str:
        """
        기사 URL에서 전체 본문을 추출합니다.
        """
        try:
            from bs4 import BeautifulSoup
            async with httpx.AsyncClient() as client:
                headers = {
                    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
                }
                response = await client.get(url, headers=headers, timeout=10.0, follow_redirects=True)
                
                if response.status_code == 200:
                    soup = BeautifulSoup(response.text, 'html.parser')
                    
                    # 불필요한 태그 제거
                    for tag in soup(["script", "style", "nav", "footer", "header", "aside", "iframe"]):
                        tag.extract()
                    
                    # 본문 추출 (article > main > body 순)
                    target = soup.find("article") or soup.find("main") or soup.body
                    if target:
                        text = target.get_text(separator='\n', strip=True)
                        # 최대 2000자로 제한
                        return text[:2000]
                        
        except Exception as e:
            print(f"Article fetch failed for {url}: {e}")
        
        return ""

    async def _get_wikipedia_context(self, claim: str) -> str:
        """
        주장과 관련된 Wikipedia 정보를 벡터 검색으로 가져옵니다.
        """
        from app.database.database import SessionLocal
        from sqlalchemy import text
        
        try:
            query_vector = await llm_client.get_embedding(claim[:100])
            if not query_vector:
                return ""
            
            def query_db():
                db = SessionLocal()
                try:
                    sql = text("""
                        SELECT title, content
                        FROM wiki_pages
                        ORDER BY embedding <=> :vector
                        LIMIT 2
                    """)
                    rows = db.execute(sql, {"vector": str(query_vector)}).fetchall()
                    
                    context_parts = []
                    for row in rows:
                        context_parts.append(f"[Wikipedia: {row.title}]\n{row.content[:500]}")
                    
                    return "\n\n".join(context_parts)
                finally:
                    db.close()
            
            loop = asyncio.get_running_loop()
            return await loop.run_in_executor(None, query_db)
            
        except Exception as e:
            print(f"Wikipedia context fetch failed: {e}")
            return ""

    async def _score_evidence(self, original_text: str, candidates: List[Dict]) -> List[Dict]:
        """
        4.2 Enhanced EvidenceScorer: 
        - 기사 전체 본문 읽기
        - Wikipedia 데이터 참조하여 사실 여부 교차 검증
        - 관련성 + 신뢰성 종합 점수 (0~5) 산출
        """
        scored_candidates = []
        
        # Wikipedia 참고 정보 가져오기 (한 번만 호출)
        wiki_context = await self._get_wikipedia_context(original_text)
        print(f"📚 Wikipedia context loaded: {len(wiki_context)} chars")
        
        for cand in candidates[:10]:
            # 1. 기사 전체 본문 가져오기
            full_content = ""
            if cand.get('url') and cand.get('source') != 'Wikipedia (Vector)':
                full_content = await self._fetch_full_article(cand['url'])
                if full_content:
                    print(f"📰 Fetched article: {cand.get('title', 'Unknown')[:30]}... ({len(full_content)} chars)")
            
            # 본문이 없으면 snippet 사용
            evidence_text = full_content if full_content else cand.get('snippet', '')
            
            # 2. Wikipedia 참조하여 종합 평가
            prompt = f"""
[팩트체크 증거 평가 Task]

당신은 팩트체커입니다. 아래 '주장'이 '증거 기사'에 의해 얼마나 검증되는지 평가하세요.
Wikipedia 참고 정보가 있다면 이를 기준 사실로 활용하여 증거의 신뢰성을 판단하세요.

## 검증 대상 주장
{original_text[:300]}

## 증거 기사 내용
출처: {cand.get('source', 'Unknown')}
제목: {cand.get('title', 'Unknown')}
본문: {evidence_text[:1000]}

## Wikipedia 참고 정보 (기준 사실)
{wiki_context[:800] if wiki_context else '(참고 정보 없음)'}

## 평가 기준
0점: 전혀 관계없거나 신뢰할 수 없는 정보
1점: 관련은 있으나 주장 검증에 도움이 안 됨
2점: 부분적으로 관련, 간접적 정보만 있음
3점: 주제가 같고 일부 사실 확인 가능
4점: 주장을 뒷받침하거나 반박하는 구체적 정보 있음
5점: Wikipedia 정보와 일치하며 주장을 명확히 검증함

## 출력
점수(숫자)만 출력하세요. 예: 4
"""
            
            score = 0
            verification_note = ""
            
            try:
                result_json = await llm_client.generate_response(
                    model=None,
                    system_prompt="You are a fact-checker. Score evidence from 0-5 based on relevance and truthfulness.",
                    user_content=prompt,
                    json_mode=False
                )
                
                # Mock Response 처리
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
            
            # 전체 본문을 가져온 경우 보너스 점수 (신뢰도 향상)
            if full_content and len(full_content) > 200:
                score = min(score + 0.3, 5.0)
                
            cand['score'] = round(score, 1)
            cand['full_content'] = full_content[:500] if full_content else None  # 저장용
            cand['wiki_verified'] = bool(wiki_context)
            scored_candidates.append(cand)
            
        return scored_candidates

collection_service = CollectionService()

