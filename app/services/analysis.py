import json
from app.core.config import settings
from app.core.llm_client import llm_client

async def analyze_claims(content: str, evidence_chunks: list) -> dict:
    """
    [Phase 3~5] 변증법적 검증 및 최종 판결 프로세스
    """
    # [Phase 3] 변증법적 검증 (Dialectical Verification)
    # 5.1 Verifier-A: 지지(Support) 관점
    draft_a = await _run_verifier_agent(content, evidence_chunks, role="consultant", stance="지지(Support)")
    
    # 5.2 Verifier-B: 반박(Refutation) 관점
    draft_b = await _run_verifier_agent(content, evidence_chunks, role="critic", stance="반박(Refutation)")
    
    # [Phase 4] 종합 및 심판 (Synthesis & Judgment)
    # 6.1 Aggregator: 품질 점수 산출 및 컷오프
    quality_score = _calculate_quality_score(evidence_chunks, draft_a, draft_b)
    
    if quality_score < 70:
        # 품질 미달 시 조기 종료 or 보류
        verdict_data = {
            "verdict": "UNVERIFIED",
            "confidence": 0.0,
            "summary": "정보 부족으로 인해 판독이 보류되었습니다.",
            "rationale": "수집된 증거의 신뢰도가 낮거나(Score < 3.0), 양측의 논리가 불충분합니다."
        }
    else:
        # 6.2 LLM Judge (GPT-4): 최종 판결
        verdict_data = await _run_llm_judge(content, evidence_chunks, draft_a, draft_b, quality_score)
    
    # [Phase 5] 정책 및 출력 (Policy & Output)
    # 7.1 Policy Guard: 인용 검증 및 안전성 체크
    final_result = _apply_policy_guard(verdict_data, evidence_chunks)
    
    return final_result

async def _run_verifier_agent(claim: str, evidence: list, role: str, stance: str) -> str:
    """
    SLM2 (Llama-3-70B급)를 사용하여 특정 관점(지지/반박)의 초안을 작성
    """
    evidence_text = "\n".join([f"- [{e.get('score', 0)}] {e.get('snippet', '')} (Source: {e.get('url', '')})" for e in evidence])
    
    prompt = f"""
    당신은 {role}입니다. 다음 주장에 대해 '{stance}'하는 입장에서 분석 보고서를 작성하세요.
    수집된 증거를 바탕으로 논리를 전개해야 하며, 증거가 부족하면 솔직하게 "근거 부족"을 명시하세요.
    
    주장: {claim}
    증거 목록:
    {evidence_text}
    
    작성 가이드:
    1. 주장을 뒷받침하거나 탄핵하는 구체적인 증거를 인용할 것.
    2. 논리적 비약 없이 차분한 어조로 작성할 것.
    """
    
    try:
        # LLM Client (SLM) 호출
        result = await llm_client.generate_response(
            model=None,  # Use default from settings.SLM_MODEL
            system_prompt=f"You are a {role} analyzing the claim.",
            user_content=prompt,
            json_mode=False
        )
        
        if "content" in result:
             return str(result["content"])
        elif "raw_content" in result:
             return str(result["raw_content"])
             
        return "Analysis failed (empty response)."
        
    except Exception as e:
        print(f"Verifier ({stance}) failed: {e}")
        return "Analysis failed due to internal error."

def _calculate_quality_score(evidence: list, draft_a: str, draft_b: str) -> float:
    """
    6.1.2 QualityScore 산출 (Heuristic)
    """
    # 1. 증거 점수 평균 (최대 50점)
    if not evidence:
        avg_evidence_score = 0
    else:
        avg_evidence_score = sum([e.get('score', 0) for e in evidence]) / len(evidence)
    
    evidence_part = (avg_evidence_score / 5.0) * 50
    
    # 2. Draft 길이 및 내용 충실도 (최대 50점) - 간단히 길이로 추정
    draft_len_score = min((len(draft_a) + len(draft_b)) / 1000 * 50, 50)
    
    return evidence_part + draft_len_score

async def _run_llm_judge(claim: str, evidence: list, draft_a: str, draft_b: str, q_score: float) -> dict:
    """
    6.2 LLM Judge (GPT-4): 최종 판결
    """
    system_prompt = f"""
    당신은 대법관(Supreme Judge)입니다. 
    사용자의 주장, 수집된 증거, 그리고 검사(Anti)와 변호사(Pro)의 의견을 종합하여 최종 판결을 내리세요.
    
    판결 요건:
    - Verdict: TRUE, FALSE, MIXED, UNVERIFIED 중 택 n1
    - Rationale: 판결의 논리적 근거를 3문장 이내로 요약
    - Output Format: JSON
    {{
        "verdict": "string",
        "confidence": float (0.0~1.0),
        "summary": "string",
        "rationale": "string"
    }}
    """
    
    user_content = f"""
    1. 사용자 주장: {claim}
    
    2. 증거 패킷 (QualityScore: {q_score}):
    {json.dumps(evidence, ensure_ascii=False, indent=2)}
    
    3. 지지측 의견 (Verifier-A):
    {draft_a}
    
    4. 반박측 의견 (Verifier-B):
    {draft_b}
    """
    
    try:
        # LLM Client (SLM) 호출 (비용 절감을 위해 무료 로컬 모델 사용)
        full_prompt = f"{system_prompt}\n\n[입력 데이터]\n{user_content}"
        
        return await llm_client.generate_response(
            model=None,  # Use default from settings.SLM_MODEL
            system_prompt=system_prompt,
            user_content=user_content,
            json_mode=True
        )
    except Exception as e:
        print(f"LLM Judge failed: {e}")
        return {"verdict": "UNVERIFIED", "confidence": 0.0, "summary": "Error", "rationale": str(e)}

def _apply_policy_guard(verdict_data: dict, evidence: list) -> dict:
    """
    7.1 Policy Guard rule enforcement
    """
    # 1. Citations Check
    if not evidence or len(evidence) == 0:
        verdict_data['verdict'] = "UNVERIFIED"
        verdict_data['rationale'] += " (Policy: No evidence found)"
        
    return verdict_data
