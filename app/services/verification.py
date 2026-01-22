from app.core.config import settings
from app.core.llm_client import llm_client
import json

async def assess_verifiability(text: str) -> dict:
    """
    [Stage 2: 검증 가능성 판단]
    입력 텍스트가 사실 검증이 가능한 객관적 주장(Claim)을 포함하고 있는지 판단합니다.
    """
    
    # LLM을 통한 검증 가능성 판단 및 핵심 주장 추출
    prompt = f"""
    당신은 팩트체크 가능성 판단관입니다. 다음 텍스트를 분석하여 사실 여부를 검증할 수 있는 '핵심 주장(Claim)'이 포함되어 있는지 판단하세요.
    
    텍스트: {text[:2000]}
    
    분석 가이드:
    1. 텍스트가 개인적인 의견, 감상, 단순 인사말 등 주관적 내용만 포함한다면 'verifiable'은 false입니다.
    2. 통계, 사건 보도, 인용, 과학적 사실 등 객관적 증거로 입증 가능한 내용이 있다면 'verifiable'은 true입니다.
    3. 검증 가능한 경우, 핵심 주장(Claim)을 1~3문장으로 요약하여 추출하세요.
    
    결과 형식 (JSON):
    {{
        "verifiable": boolean,
        "reason": "판단 근거 요약",
        "claims": ["주장1", "주장2"]
    }}
    """
    
        # SLM 사용
        response = await llm_client.generate_response(
            model=None,  # Use default from settings.SLM_MODEL
            system_prompt="You are a fact-check feasibility assessor.",
            user_content=prompt,
            json_mode=True
        )
        
        return response


async def verify_analysis(inference_data: dict) -> dict:
    """
    [판단계층] 추론 결과의 정확성과 근거 적합성(Grounding Precision)을 최종 판정함
    """
    prompt = f"""
    당신은 최종 검증관(Verifier)입니다. 분석 에이전트의 추론 결과가 근거와 일치하는지 확인하십시오.
    
    분석 데이터: {inference_data}
    
    판단 기준:
    - Grounding Precision이 0.90 미만이면 'UNVERIFIED' 라벨을 부여할 것.
    - 환각(Hallucination)이 감지되면 'FALSE' 또는 'REFUSED'로 처리할 것.
    - 최종 확신도(confidence)를 0.0에서 1.0 사이로 산출할 것.
    
    출력 형식 (JSON):
    {{
        "verdict": "TRUE" | "FALSE" | "MIXED" | "UNVERIFIED",
        "confidence": 0.0 ~ 1.0,
        "feedback": "재작업을 위한 피드백 (필요시)"
    }}
    """
    
    try:
        response = await llm_client.generate_with_slm(
            model="glm4b",
            prompt=prompt,
            schema={"type": "object"}
        )
        
        if "response" in response:
             try:
                 return json.loads(response["response"])
             except:
                 pass
        elif "verdict" in response:
             return response
             
    except Exception as e:
        print(f"Verify analysis failed: {e}")

    # Fallback
    return {"verdict": "UNVERIFIED", "confidence": 0.0, "feedback": "Verification failed"}