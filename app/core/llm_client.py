from typing import Dict, Any, Optional
import httpx
import json
from openai import AsyncOpenAI
from app.core.config import settings

class LLMClient:
    """
    통합 LLM 클라이언트
    - External: OpenAI GPT-4 Turbo (Complex Reasoning, Final Judgment)
    - Internal: SLM Engine (Simple Logic, Query Gen, Evidence Scoring)
    """
    def __init__(self):
        # OpenAI Client 초기화
        self.openai_client = AsyncOpenAI(api_key=settings.OPENAI_API_KEY)
        
        # Internal SLM 설정
        self.slm_url = settings.SLM_ENGINE_URL
        self.http_client = httpx.AsyncClient(timeout=60.0)

    async def generate_with_slm(self, model: str, prompt: str, schema: Optional[Dict] = None) -> Dict[str, Any]:
        """
        내부 SLM 엔진 호출 (Llama-3-8B etc)
        :param model: 모델명 (예: 'glm4b', 'llama3-8B')
        :param prompt: 입력 프롬프트
        :param schema: (Optional) JSON 출력을 강제하기 위한 스키마
        :return: JSON 파싱된 응답
        """
        payload = {
            "model": model,
            "prompt": prompt,
            "stream": False,
            "format": "json" if schema else None
        }

        try:
            response = await self.http_client.post(self.slm_url, json=payload)
            response.raise_for_status()
            
            result = response.json()
            # SLM 엔진마마다 응답 구조가 다를 수 있음. 여기서는 Ollama 스타일 가정 ('response' 필드에 텍스트)
            content = result.get("response", "")
            
            # JSON 파싱 시도
            try:
                return json.loads(content)
            except json.JSONDecodeError:
                # JSON 파싱 실패 시 raw text를 dict로 감싸 반환 (Fallback)
                return {"raw_content": content, "error": "json_parse_failed"}
                
        except httpx.HTTPError as e:
            print(f"SLM Engine Connection Failed: {str(e)}")
            # 장애 시 빈 딕셔너리 또는 에러 정보 반환 (상위 로직에서 처리)
            return {"error": f"SLM Connection Error: {str(e)}"}

    async def generate_with_openai(self, model: str, system_prompt: str, user_content: str, json_mode: bool = True) -> Dict[str, Any]:
        """
        OpenAI API 호출 (GPT-4)
        :param model: 모델명 (예: 'gpt-4-turbo-preview')
        :param system_prompt: 시스템 페르소나 및 지시사항
        :param user_content: 실제 분석할 Context
        :param json_mode: JSON 포맷 강제 여부
        :return: JSON 파싱된 응답
        """
        try:
            response = await self.openai_client.chat.completions.create(
                model=model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_content}
                ],
                response_format={"type": "json_object"} if json_mode else None,
                temperature=0.1 # 팩트체크이므로 창의성 최소화
            )
            
            content = response.choices[0].message.content
            
            if json_mode:
                return json.loads(content)
            else:
                return {"content": content}
                
        except Exception as e:
            print(f"OpenAI API Error: {str(e)}")
            return {"error": f"OpenAI Error: {str(e)}"}

    async def get_embedding(self, text: str) -> list[float]:
        """
        OpenAI Embeddings API 호출 (text-embedding-3-small)
        """
        try:
            # 줄바꿈 등은 공백으로 치환하는 것이 일반적
            text = text.replace("\n", " ")
            response = await self.openai_client.embeddings.create(
                input=[text],
                model="text-embedding-3-small"
            )
            return response.data[0].embedding
        except Exception as e:
            print(f"Embedding Error: {e}")
            return []

    async def close(self):
        """리소스 정리"""
        await self.http_client.aclose()
        await self.openai_client.close()

# Singleton Instance
llm_client = LLMClient()
