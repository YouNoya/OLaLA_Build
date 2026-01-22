import re
import httpx
import unicodedata
from bs4 import BeautifulSoup
from fastapi import HTTPException

class PreprocessingService:
    async def clean_content(self, url: str | None = None, text: str | None = None) -> dict:
        """
        [Stage 1: 입력 데이터 정제]
        URL 또는 텍스트 입력을 받아 분석 가능한 형태의 정제된 텍스트로 변환합니다.
        HTML 파싱, 광고/불필요 요소 제거, 정규표현식 기반 텍스트 정규화를 수행합니다.
        반환값은 전체 본문과 문장 단위 리스트를 포함하는 딕셔너리입니다.
        """
        raw_text = ""
        
        # 1. URL 입력 시 웹 크롤링 및 파싱
        if url:
            raw_text = await self._fetch_and_parse_url(url)
        elif text:
            raw_text = text
        else:
            raise HTTPException(status_code=400, detail="URL 또는 텍스트 입력이 필요합니다.")
            
        # 2. 텍스트 정제 (Rule-based Filtering & Normalization)
        cleaned_text = self._clean_text(raw_text)
        
        # 3. 문장 단위 분리 (Sentence Splitting)
        sentences = self._split_sentences(cleaned_text)
        
        # 4. 최소 길이 검증
        # 4. 최소 길이 검증 (해제)
        # if len(cleaned_text) < 10:
        #     raise HTTPException(status_code=400, detail="분석할 본문 내용이 너무 짧습니다. (10자 미만)")
            
        return {
            "full_text": cleaned_text,
            "sentences": sentences
        }

    async def _fetch_and_parse_url(self, url: str) -> str:
        """
        3.1.1 URL 본문 추출 및 클렌징
        DOM 트리에서 article, main, content 등 본문일 확률이 높은 요소를 우선적으로 파싱합니다.
        """
        try:
            async with httpx.AsyncClient() as client:
                headers = {
                    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36"
                }
                response = await client.get(url, headers=headers, timeout=10.0)
                response.raise_for_status()
                
                soup = BeautifulSoup(response.text, 'html.parser')
                
                # 불필요한 태그 제거 (Script, Style, Nav, Footer, Aside, Iframe, Ad 관련)
                for tag in soup(["script", "style", "nav", "footer", "header", "aside", "iframe", "form", "noscript"]):
                    tag.extract()
                
                # 광고/메뉴 클래스나 ID를 가진 요소 제거 (간단한 휴리스틱)
                garbage_selectors = [
                    ".ad", ".advertisement", ".banner", ".menu", ".sidebar", ".footer", 
                    "#ad", "#banner", "#footer", ".cookie-consent"
                ]
                for selector in garbage_selectors:
                    for element in soup.select(selector):
                        element.extract()

                # 본문 추출 전략: article 태그 우선, 없으면 main, 없으면 body
                target_element = soup.find("article") or soup.find("main") or soup.body
                
                if target_element:
                    text = target_element.get_text(separator='\n')
                else:
                    text = soup.get_text(separator='\n')
                    
                return text
        except Exception as e:
            print(f"URL Fetch Error: {e}")
            raise HTTPException(status_code=400, detail=f"URL 내용을 가져오는데 실패했습니다: {str(e)}")

    def _clean_text(self, text: str) -> str:
        """
        3.1.2 입력 정규화 (Normalization)
        유니코드 정규화(NFKC) 및 불필요한 패턴 제거를 수행합니다.
        """
        # 1. 유니코드 정규화 (NFKC)
        text = unicodedata.normalize('NFKC', text)
        
        # 2. 이메일 주소 제거
        text = re.sub(r'[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}', '', text)
        
        # 3. 불필요한 공백 및 줄바꿈 정리
        # 연속된 줄바꿈은 보존하되(문단 구분), 과도한 공백은 하나로 축소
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
            r"기자 = .*" # 기자 이름 패턴 예시
        ]
        for pattern in ad_patterns:
            text = re.sub(pattern, '', text, flags=re.IGNORECASE)
            
        return text.strip()

    def _split_sentences(self, text: str) -> list[str]:
        """
        3.1.2 문장 단위 분리 (Sentence Splitting)
        긴 텍스트를 논리적 단위로 쪼개어 임베딩 및 분석의 정확도를 높입니다.
        간단한 규칙 기반 분리(마침표, 물음표, 느낌표 뒤) 사용.
        """
        # 단순 정규식 분리 (한국어/영어 고려)
        # 문장 끝(.!?) 뒤에 공백이 오거나 문자열 끝인 경우 분리
        sentences = re.split(r'(?<=[.?!])\s+', text)
        return [s.strip() for s in sentences if s.strip()]

preprocessing_service = PreprocessingService()
