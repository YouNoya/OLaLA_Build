import re
import httpx
import unicodedata
from datetime import datetime
from urllib.parse import urlparse
from bs4 import BeautifulSoup
from fastapi import HTTPException
from typing import Optional, List, Dict, Any

class PreprocessingService:
    """
    [Stage 1: 입력 데이터 정제 및 구조화]
    
    주요 기능:
    1. URL/텍스트 입력 정제 (Normalization)
    2. 핵심 주장(Claim) 추출
    3. Wikipedia 기반 배경지식(Baseline) 조회
    4. 메타데이터 수집 (제목, 출처, 시간)
    5. 구조화된 출력 스키마 생성
    """
    
    async def clean_content(
        self, 
        url: str | None = None, 
        text: str | None = None,
        request_id: str | None = None
    ) -> Dict[str, Any]:
        """
        [Stage 1: 입력 데이터 정제 및 구조화]
        
        Returns:
            구조화된 출력 스키마:
            {
                "request_id": str,
                "original_context": { title, source, timestamp, input_type },
                "extracted_claims": [ { id, text, wiki_baseline, verifiability, claim_type } ],
                "search_constraints": { language, search_depth },
                "full_text": str,
                "sentences": list[str]
            }
        """
        raw_text = ""
        metadata = {
            "title": None,
            "source": None,
            "timestamp": datetime.now().isoformat(),
            "input_type": "text"
        }
        
        # 1. URL 입력 시 웹 크롤링 및 메타데이터 추출
        if url:
            raw_text, url_metadata = await self._fetch_and_parse_url(url)
            metadata.update(url_metadata)
            metadata["input_type"] = "url"
        elif text:
            raw_text = text
        else:
            raise HTTPException(status_code=400, detail="URL 또는 텍스트 입력이 필요합니다.")
            
        # 2. 텍스트 정제 (Rule-based Filtering & Normalization)
        cleaned_text = self._clean_text(raw_text)
        
        # 3. 문장 단위 분리 (Sentence Splitting)
        sentences = self._split_sentences(cleaned_text)
        
        # 4. 핵심 주장(Claim) 추출
        extracted_claims = await self._extract_claims(sentences)
        
        # 5. 각 Claim에 대한 Wikipedia Baseline 조회
        for claim in extracted_claims:
            claim["wiki_baseline"] = await self._fetch_wiki_baseline(claim["text"])
        
        # 6. 검색 제약조건 설정
        search_constraints = self._determine_search_constraints(cleaned_text, extracted_claims)
        
        # 7. 구조화된 출력 반환
        return {
            "request_id": request_id,
            "original_context": metadata,
            "extracted_claims": extracted_claims,
            "search_constraints": search_constraints,
            "full_text": cleaned_text,
            "sentences": sentences
        }

    async def _fetch_and_parse_url(self, url: str) -> tuple[str, dict]:
        """
        3.1.1 URL 본문 추출 및 메타데이터 수집
        
        Returns:
            (본문 텍스트, 메타데이터 딕셔너리)
        """
        metadata = {
            "title": None,
            "source": None
        }
        
        try:
            async with httpx.AsyncClient() as client:
                headers = {
                    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36"
                }
                response = await client.get(url, headers=headers, timeout=10.0)
                response.raise_for_status()
                
                soup = BeautifulSoup(response.text, 'html.parser')
                
                # 메타데이터 추출
                # 제목: <title> 또는 og:title
                title_tag = soup.find("meta", property="og:title")
                if title_tag and title_tag.get("content"):
                    metadata["title"] = title_tag["content"]
                elif soup.title:
                    metadata["title"] = soup.title.string
                
                # 출처: 도메인에서 추출
                parsed_url = urlparse(url)
                metadata["source"] = parsed_url.netloc
                
                # 불필요한 태그 제거
                for tag in soup(["script", "style", "nav", "footer", "header", "aside", "iframe", "form", "noscript"]):
                    tag.extract()
                
                # 광고/메뉴 클래스 제거
                garbage_selectors = [
                    ".ad", ".advertisement", ".banner", ".menu", ".sidebar", ".footer", 
                    "#ad", "#banner", "#footer", ".cookie-consent"
                ]
                for selector in garbage_selectors:
                    for element in soup.select(selector):
                        element.extract()

                # 본문 추출
                target_element = soup.find("article") or soup.find("main") or soup.body
                
                if target_element:
                    text = target_element.get_text(separator='\n')
                else:
                    text = soup.get_text(separator='\n')
                    
                return text, metadata
                
        except Exception as e:
            print(f"URL Fetch Error: {e}")
            raise HTTPException(status_code=400, detail=f"URL 내용을 가져오는데 실패했습니다: {str(e)}")

    def _clean_text(self, text: str) -> str:
        """
        3.1.2 입력 정규화 (Normalization)
        """
        # 1. 유니코드 정규화 (NFKC)
        text = unicodedata.normalize('NFKC', text)
        
        # 2. 이메일 주소 제거
        text = re.sub(r'[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}', '', text)
        
        # 3. 불필요한 공백 및 줄바꿈 정리
        lines = []
        for line in text.split('\n'):
            stripped = line.strip()
            if stripped:
                lines.append(stripped)
        text = '\n'.join(lines)
        
        # 4. 일반적인 광고 문구 패턴 제거
        ad_patterns = [
            r"Copyright ©.*",
            r"All rights reserved",
            r"구독신청",
            r"무단 전재 및 재배포 금지",
            r"기자 = .*"
        ]
        for pattern in ad_patterns:
            text = re.sub(pattern, '', text, flags=re.IGNORECASE)
            
        return text.strip()

    def _split_sentences(self, text: str) -> list[str]:
        """
        3.1.2 문장 단위 분리 (Sentence Splitting)
        """
        sentences = re.split(r'(?<=[.?!])\s+', text)
        return [s.strip() for s in sentences if s.strip()]

    async def _extract_claims(self, sentences: List[str]) -> List[Dict[str, Any]]:
        """
        3.1.3 핵심 주장(Claim) 추출
        
        SLM을 사용하여 검증 가능한 주장을 추출합니다.
        검증 가능성이 낮은 의견/감정 문장은 제외합니다.
        """
        from app.core.llm_client import llm_client
        import json
        
        # 문장이 너무 많으면 앞부분만 처리 (비용 절감)
        target_sentences = sentences[:10]
        sentences_text = "\n".join([f"{i+1}. {s}" for i, s in enumerate(target_sentences)])
        
        # 원본 입력 텍스트를 명확히 전달
        original_input = " ".join(target_sentences)
        
        prompt = f"""### 역할 ###
당신은 팩트체크 전문가입니다. 아래 입력 문장에서 '사실 검증이 가능한 주장'만 추출하세요.

### 중요 규칙 ###
⚠️ 입력 문장에 기반하여 '검증 대상'을 명확히 하세요.
⚠️ 의문문이나 추측성 문장은 "평서문(명제)" 형태로 변환하세요. (예: "~인가?" -> "~이다")
⚠️ 불필요한 감탄사, 접속사, 의문형 어미("진짜야?", "이게 맞아?")는 제거하세요.

### 입력 문장 ###
{sentences_text}

### 추출 기준 ###
- 검증 가능: 구체적 수치, 날짜, 사건, 인물의 행위가 포함된 문장
- 제외 대상: 단순 의견, 감정, 질문 그 자체

### 변환 예시 ###
- 입력: "비트코인이 10만달러 갔다는데 진짜야?" -> 출력: "비트코인이 10만달러를 돌파했다"
- 입력: "삼성전자가 망한다는게 사실인가요" -> 출력: "삼성전자의 파산설이 존재한다"

### 분류 기준 ###
- claim_type: "statistic"(수치/통계), "event"(사건/행위), "quote"(인용)
- verifiability: "high"(공식자료 검증 가능), "medium"(교차검증 필요), "low"(검증 어려움)

### 출력 형식 (JSON 배열만) ###
[{{"id": 1, "text": "원문에서 추출한 주장", "verifiability": "medium", "claim_type": "event"}}]

검증 가능한 주장이 없으면 빈 배열 []을 반환하세요.
"""

        try:
            result = await llm_client.generate_response(
                model=None,
                system_prompt="You are a fact-check claim extractor. Extract claims ONLY from the provided input. Do NOT generate new content.",
                user_content=prompt,
                json_mode=True
            )
            
            # 결과 파싱 강화
            claims = self._parse_claims_response(result, original_input)
            
            if claims:
                return claims
            
            # Fallback: 입력 문장 그대로 사용
            return self._fallback_claims(sentences[:3])
            
        except Exception as e:
            print(f"Claim extraction failed: {e}")
            return self._fallback_claims(sentences[:3])
    
    def _parse_claims_response(self, result: Any, original_input: str) -> List[Dict[str, Any]]:
        """
        SLM 응답 파싱 및 검증 - Hallucination 필터링
        """
        import json
        
        claims = []
        
        # 결과가 리스트인 경우
        if isinstance(result, list):
            claims = result
        elif isinstance(result, dict):
            # 다양한 응답 형식 처리
            for key in ["claims", "extracted_claims", "result"]:
                if key in result and isinstance(result[key], list):
                    claims = result[key]
                    break
            
            # raw_content나 response 키 확인
            if not claims:
                for key in ["raw_content", "response", "content"]:
                    if key in result:
                        try:
                            parsed = json.loads(str(result[key]))
                            if isinstance(parsed, list):
                                claims = parsed
                                break
                        except:
                            pass
        
        # Hallucination 필터링: 원본에 없는 주장 제거
        validated_claims = []
        original_lower = original_input.lower()
        
        for claim in claims:
            if not isinstance(claim, dict):
                continue
                
            claim_text = claim.get("text", "")
            if not claim_text:
                continue
            
            # 주장 텍스트의 핵심 키워드가 원본에 있는지 확인
            keywords = [w for w in claim_text.split() if len(w) > 2]
            match_count = sum(1 for kw in keywords if kw.lower() in original_lower)
            
            # 최소 50% 키워드 매칭 또는 3개 이상 매칭
            if len(keywords) > 0 and (match_count / len(keywords) >= 0.5 or match_count >= 3):
                validated_claims.append({
                    "id": claim.get("id", len(validated_claims) + 1),
                    "text": claim_text,
                    "verifiability": claim.get("verifiability", "medium"),
                    "claim_type": claim.get("claim_type", "event"),
                    "wiki_baseline": ""
                })
        
        return validated_claims
    
    
    def _fallback_claims(self, sentences: List[str]) -> List[Dict[str, Any]]:
        """
        SLM 실패 시 기본 Claim 생성
        """
        claims = []
        for i, sent in enumerate(sentences):
            if len(sent) > 10:  # 최소 길이 필터
                claims.append({
                    "id": i + 1,
                    "text": sent,
                    "verifiability": "medium",
                    "claim_type": "event",
                    "wiki_baseline": ""
                })
        return claims

    async def _fetch_wiki_baseline(self, claim_text: str) -> str:
        """
        3.1.4 Wikipedia 기반 배경지식(Baseline) 조회
        
        주장에서 핵심 키워드를 추출하여 정확도 높은 배경지식을 검색합니다.
        문장 전체 검색 시 노이즈(백신 등)가 섞이는 문제를 방지합니다.
        """
        from app.core.llm_client import llm_client
        import asyncio
        
        try:
            # 1. 핵심 검색 키워드 추출 (LLM)
            keyword_prompt = f"""
            주어진 문장에서 위키백과를 검색할 가장 중요한 '핵심 키워드' 1개만 추출하세요.
            반드시 명사 형태여야 합니다.
            
            문장: {claim_text}
            
            출력 형식: 키워드 (설명 없이 단어만 출력)
            """
            
            search_keyword = await llm_client.generate_response(
                model=None,
                system_prompt="Extract the single most important search keyword (noun entity) from the text.",
                user_content=keyword_prompt
            )
            search_keyword = search_keyword.strip().replace('"', '').replace("'", "")
            
            # 키워드가 너무 길면(문장 형태) 앞부분만 자름
            if len(search_keyword) > 20:
                search_keyword = search_keyword.split()[0]
            
            # 2. 핵심 키워드로 임베딩 생성 및 검색
            query_vector = await llm_client.get_embedding(search_keyword)
            if not query_vector:
                return ""
            
            # 3. Wikipedia Vector DB 검색
            from app.database.database import SessionLocal
            from sqlalchemy import text
            
            loop = asyncio.get_running_loop()
            
            def query_wiki_db():
                db = SessionLocal()
                try:
                    # pgvector 코사인 거리 (<=>) 사용
                    sql = text("""
                        SELECT title, content
                        FROM wiki_pages
                        ORDER BY embedding <=> :vector
                        LIMIT 1
                    """)
                    row = db.execute(sql, {"vector": str(query_vector)}).fetchone()
                    
                    if row:
                        content = row.content[:500] if row.content else ""
                        return f"[{row.title}] {content}..."
                    return ""
                except Exception as e:
                    print(f"Wiki baseline query error: {e}")
                    return ""
                finally:
                    db.close()
            
            baseline = await loop.run_in_executor(None, query_wiki_db)
            return baseline
            
        except Exception as e:
            print(f"Wiki Baseline Error: {e}")
            return ""
            return baseline
            
        except Exception as e:
            print(f"Wiki baseline fetch failed: {e}")
            return ""

    def _determine_search_constraints(
        self, 
        text: str, 
        claims: List[Dict[str, Any]]
    ) -> Dict[str, str]:
        """
        3.1.5 검색 제약조건 결정
        
        텍스트 특성에 따라 검색 깊이와 언어를 결정합니다.
        """
        # 언어 감지 (간단한 휴리스틱)
        korean_ratio = len(re.findall(r'[가-힣]', text)) / max(len(text), 1)
        language = "ko" if korean_ratio > 0.3 else "en"
        
        # 검색 깊이 결정
        # high: 통계/수치가 포함된 경우
        # medium: 일반 사건 주장
        # low: 의견성 주장이 많은 경우
        
        high_verifiability_count = sum(1 for c in claims if c.get("verifiability") == "high")
        statistic_count = sum(1 for c in claims if c.get("claim_type") == "statistic")
        
        if statistic_count > 0 or high_verifiability_count >= 2:
            search_depth = "high"
        elif high_verifiability_count > 0:
            search_depth = "medium"
        else:
            search_depth = "low"
        
        return {
            "language": language,
            "search_depth": search_depth
        }


preprocessing_service = PreprocessingService()
