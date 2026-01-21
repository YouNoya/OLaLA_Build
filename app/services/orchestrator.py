import logging
import time
from typing import Dict, Any, Optional

# Import Services
from app.services.preprocessing import preprocessing_service
from app.services.collection import collection_service
from app.services.analysis import analyze_claims

logger = logging.getLogger(__name__)

class OrchestratorService:
    """
    [Pipeline Orchestrator]
    전체 10단계 팩트체크 파이프라인을 조율(Coordinate)하는 서비스입니다.
    
    Flow:
    1. Preprocessing (Clean & Normalize)
    2. Collection (QueryGen -> Search -> Score -> Filter)
    3. Analysis (Verification -> Aggregation -> Judgment)
    """
    
    async def execute_pipeline(self, request_id: str, text: Optional[str] = None, url: Optional[str] = None) -> Dict[str, Any]:
        start_time = time.time()
        logger.info(f"[{request_id}] Pipeline started. Input length: {len(text) if text else 0}")
        
        try:
            # ----------------------------------------------------------------
            # [Stage 1] Preprocessing (Context Structuring)
            # ----------------------------------------------------------------
            logger.info(f"[{request_id}] Stage 1: Preprocessing...")
            # URL 입력이 있으면 우선시, 없으면 텍스트 사용
            clean_data = await preprocessing_service.clean_content(url=url, text=text)
            
            cleaned_text = clean_data.get("full_text", "")
            sentences = clean_data.get("sentences", [])
            
            if not cleaned_text:
                raise ValueError("Preprocessed text is empty.")

            # ----------------------------------------------------------------
            # [Stage 2 ~ 5] Evidence Acquisition (Collection)
            # ----------------------------------------------------------------
            logger.info(f"[{request_id}] Stage 2-5: Collecting Evidence...")
            # collect_evidence 내부에서 QueryGen -> Search -> Score -> Top-K 수행
            evidence_pack = await collection_service.collect_evidence(cleaned_text)
            
            logger.info(f"[{request_id}] Collected {len(evidence_pack)} high-quality evidence items.")
            
            # (Policy) 증거가 아예 없으면 조기 종료 가능하지만, 
            # Analysis 단계의 Policy Guard에서 처리하도록 남겨둠 (UNVERIFIED 판정을 위해)
            
            # ----------------------------------------------------------------
            # [Stage 6 ~ 10] Dialectical Verification & Judgment (Analysis)
            # ----------------------------------------------------------------
            logger.info(f"[{request_id}] Stage 6-10: Analyzing & Judging...")
            # analyze_claims 내부에서 Verifier A/B -> Aggregator -> Judge -> Policy 수행
            final_result = await analyze_claims(cleaned_text, evidence_pack)
            
            # 메타데이터 주입
            final_result["request_id"] = request_id
            final_result["processing_time"] = round(time.time() - start_time, 2)
            final_result["evidence_count"] = len(evidence_pack)
            
            logger.info(f"[{request_id}] Pipeline completed. Verdict: {final_result.get('verdict')}")
            return final_result

        except Exception as e:
            logger.error(f"[{request_id}] Pipeline failed: {e}", exc_info=True)
            # 에러 발생 시 안전한 Fallback 응답 반환
            return {
                "request_id": request_id,
                "verdict": "ERROR",
                "confidence": 0.0,
                "summary": "An internal error occurred during the fact-checking process.",
                "rationale": str(e),
                "evidence": [],
                "processing_time": round(time.time() - start_time, 2)
            }

# Singleton Instance
orchestrator_service = OrchestratorService()
