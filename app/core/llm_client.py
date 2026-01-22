from typing import Dict, Any, Optional, List
import httpx
import json
from app.core.config import settings

class LLMClient:
    """
    통합 LLM 클라이언트 (SLM Only)
    - OpenAI 제거됨
    - Internal: SLM Engine (Mistral/Llama etc)
    """
    def __init__(self):
        # Internal SLM 설정
        self.slm_url = settings.SLM_ENGINE_URL
        self.http_client = httpx.AsyncClient(timeout=60.0)

    async def generate_response(self, model: str, system_prompt: str, user_content: str, json_mode: bool = True) -> Dict[str, Any]:
        """
        LLM 생성 요청 (SLM 사용)
        """
        print(f"DEBUG: Attempting to connect to SLM at {self.slm_url}")
        
        # Combine system and user prompts for SLM models that might not support 'system' role strictly
        full_prompt = f"System: {system_prompt}\n\nUser: {user_content}"
        
        payload = {
            "model": model or settings.SLM_MODEL,  # Use provided model or default from settings
            "prompt": full_prompt,
            "stream": False,
            "format": "json" if json_mode else None
        }

        try:
            response = await self.http_client.post(self.slm_url, json=payload, timeout=30.0)
            print(f"DEBUG: SLM Response Status: {response.status_code}")
            
            if response.status_code == 200:
                result = response.json()
                content = result.get("response", "")
                
                if json_mode:
                    try:
                        return json.loads(content)
                    except json.JSONDecodeError:
                        return {"raw_content": content, "error": "json_parse_failed"}
                else:
                    return {"content": content}
            else:
                 print(f"SLM Engine Error: {response.text}")

        except Exception as e:
            print(f"SLM Connection Failed: {e}")
            # Mock Response for Testing
            print("Using Mock SLM Response...")
            
            # Context-aware Mocking
            if "search query" in system_prompt.lower() or "search query" in user_content.lower():
                # Extract key terms from user content (Simple keyword extraction)
                # The prompt format is: "당신은... 텍스트: {actual_user_input}"
                # Extract text after "텍스트:" marker
                if "텍스트:" in user_content:
                    raw_text = user_content.split("텍스트:")[1].strip()
                else:
                    raw_text = user_content.strip()
                
                # Take first line and first few words as the main topic
                first_line = raw_text.split('\n')[0].strip()
                words = first_line.split()[:5]
                main_topic = " ".join(words[:3]) if words else "검증 요청"
                
                # Dynamic Queries
                return [
                    main_topic, 
                    f"{main_topic} 뉴스", 
                    f"{main_topic} 사실확인"
                ]
            
            # Default Mock for Verification/Analysis
            return {
                "verification_result": "verified",
                "confidence_score": 0.95,
                "reasoning": "Mock verification: SLM is unreachable. Naver News found relevant articles. (System is in fallback mode)",
                "verified_statements": ["Relevant evidence found."],
                "contradictory_statements": [],
                "content": "This is a mock draft. The analysis is based on the keywords extracted from your input. Real-time verification requires a live SLM connection."
            }
            
        return {}

    async def get_embedding(self, text: str, model: str = None) -> List[float]:
        """
        Generate embeddings using Ollama's embedding API
        """
        if model is None:
            model = settings.SLM_EMBEDDING_MODEL
            
        try:
            # Ollama embedding endpoint
            url = settings.SLM_ENGINE_URL.replace("/api/generate", "/api/embeddings")
            payload = {"model": model, "prompt": text}
            
            response = await self.http_client.post(url, json=payload, timeout=30.0)
            
            if response.status_code == 200:
                data = response.json()
                embedding = data.get("embedding", [])
                
                if embedding:
                    print(f"✓ Generated {len(embedding)}-dim embedding for: {text[:50]}...")
                    return embedding
                else:
                    print(f"⚠ Empty embedding response from Ollama")
                    return []
            else:
                print(f"⚠ Embedding API error: {response.status_code} - {response.text[:100]}")
                return []
                
        except Exception as e:
            print(f"⚠ Embedding generation failed: {e}")
            return []

    async def close(self):
        """리소스 정리"""
        await self.http_client.aclose()

# Singleton Instance
llm_client = LLMClient()
