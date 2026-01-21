from openai import AsyncOpenAI
from app.core.config import settings

client = AsyncOpenAI(api_key=settings.OPENAI_API_KEY)

async def assess_verifiability(text: str) -> dict:
    """
    [Stage 2: 검증 가능성 판단]
    입력 텍스트가 사실 검증이 가능한 객관적 주장(Claim)을 포함하고 있는지 판단합니다.
    Rule-based 필터와 경량 LLM 분류 기법을 결합하여 판단합니다.
    """
    # 1. 길이 및 기본 Rule 필터 (너무 짧거나 긴 경우 등) - Preprocessing에서 일부 처리했으나 여기서 추가 확인 가능
    
    # 2. LLM을 통한 검증 가능성 판단 및 핵심 주장 추출
    prompt = f"""
    당신은 팩트체크 가능성 판단관입니다. 다음 텍스트를 분석하여 사실 여부를 검증할 수 있는 '핵심 주장(Claim)'이 포함되어 있는지 판단하세요.
    
    텍스트: {text[:2000]} # 토큰 제한 고려하여 앞부분만 우선 분석하거나 전체 분석
    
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
    
    try:
        response = await client.chat.completions.create(
            model="gpt-4-turbo", # 또는 더 가벼운 모델 사용 가능 (gpt-3.5-turbo)
            messages=[{"role": "system", "content": prompt}],
            response_format={ "type": "json_object" }
        )
        import json
        result = json.loads(response.choices[0].message.content)
        return result
    except Exception as e:
        print(f"Verifiability check failed: {e}")
        # 에러 발생 시 보수적으로 통과시키거나 실패 처리
        return {"verifiable": True, "reason": "Verification check error, proceeding cautiously.", "claims": []}

async def verify_analysis(inference_data: dict) -> dict:
    """
    [판단계층] 추론 결과의 정확성과 근거 적합성(Grounding Precision)을 최종 판정함
    """
    # PRD 4.1절 메트릭 기반 판단 로직 [cite: 167-171, 1147]
    prompt = f"""
    당신은 최종 검증관(Verifier)입니다. 분석 에이전트의 추론 결과가 근거와 일치하는지 확인하십시오.
    
    분석 데이터: {inference_data}
    
    판단 기준:
    - Grounding Precision이 0.90 미만이면 'UNVERIFIED' 라벨을 부여할 것[cite: 171, 183].
    - 환각(Hallucination)이 감지되면 'FALSE' 또는 'REFUSED'로 처리할 것[cite: 175, 1338].
    - 최종 확신도(confidence)를 0.0에서 1.0 사이로 산출할 것[cite: 86, 768].
    """
    
    response = await client.chat.completions.create(
        model="gpt-4-turbo",
        messages=[{"role": "system", "content": prompt}]
    )
    
    # PRD v1.1 표준 결과 스키마에 맞춘 데이터 구조화 [cite: 82-113]
    return response.choices[0].message.content