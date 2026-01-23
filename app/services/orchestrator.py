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
    
    async def execute_pipeline(self, request_id: str, text: Optional[str] = None, url: Optional[str] = None, model: Optional[str] = None) -> Dict[str, Any]:
        from app.database.database import SessionLocal
        from app.database.models import ProcessingJob
        from app.core.config import settings
        import json
        
        start_time = time.time()
        logger.info(f"[{request_id}] Pipeline started. Input length: {len(text) if text else 0}, Model: {model or settings.SLM_MODEL}")
        
        db = SessionLocal()
        # Store model selection for this request (will be passed to LLM calls if needed)
        self.current_model = model  # Temporary storage for this pipeline run
        
        try:
            # Create Job Record
            job = ProcessingJob(id=request_id, status="processing")
            db.add(job)
            db.commit()

            # ----------------------------------------------------------------
            # [Stage 1] Preprocessing (Context Structuring)
            # ----------------------------------------------------------------
            logger.info(f"[{request_id}] Stage 1: Preprocessing...")
            # URL 입력이 있으면 우선시, 없으면 텍스트 사용
            # request_id를 전달하여 구조화된 출력 생성
            structured_data = await preprocessing_service.clean_content(
                url=url, 
                text=text,
                request_id=request_id
            )
            
            cleaned_text = structured_data.get("full_text", "")
            sentences = structured_data.get("sentences", [])
            extracted_claims = structured_data.get("extracted_claims", [])
            
            if not cleaned_text:
                raise ValueError("Preprocessed text is empty.")
            
            logger.info(f"[{request_id}] Stage 1 완료: {len(extracted_claims)}개 Claim 추출됨")

            # ----------------------------------------------------------------
            # [Stage 2 ~ 5] Evidence Acquisition (Collection)
            # ----------------------------------------------------------------
            logger.info(f"[{request_id}] Stage 2-5: Collecting Evidence...")
            # 구조화된 데이터 전체를 Stage 2에 전달 (Claim, Baseline, 메타데이터 포함)
            evidence_pack = await collection_service.collect_evidence(structured_data)
            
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
            final_result["evidence"] = evidence_pack # UI 표시용 증거 목록 추가
            final_result["model_used"] = model or settings.SLM_MODEL  # 사용된 모델 정보
            
            logger.info(f"[{request_id}] Pipeline completed. Verdict: {final_result.get('verdict')}")
            
            # Update Job Record (Success)
            job.status = "completed"
            job.result = json.dumps(final_result, ensure_ascii=False)
            db.commit()
            
            return final_result

        except Exception as e:
            logger.error(f"[{request_id}] Pipeline failed: {e}", exc_info=True)
            # 에러 발생 시 안전한 Fallback 응답 반환
            error_result = {
                "request_id": request_id,
                "verdict": "ERROR",
                "confidence": 0.0,
                "summary": "An internal error occurred during the fact-checking process.",
                "rationale": str(e),
                "evidence": [],
                "processing_time": round(time.time() - start_time, 2)
            }
            
            # Update Job Record (Failure)
            if 'db' in locals():
                try:
                    job.status = "failed"
                    job.result = json.dumps(error_result, ensure_ascii=False)
                    db.commit()
                except:
                    pass
            
            return error_result
        finally:
            if 'db' in locals():
                db.close()
    
    async def execute_pipeline_with_progress(
        self,
        request_id: str,
        text: str = None,
        url: str = None,
        model: str = None,
        websocket = None
    ):
        """
        Execute fact-checking pipeline with real-time progress updates via WebSocket
        
        Args:
            request_id: Unique request identifier
            text: Input text to verify
            url: Optional URL to fetch content from
            model: Optional SLM model selection
            websocket: WebSocket connection for progress updates
        """
        import time
        from app.services.preprocessing import preprocessing_service
        from app.services.collection import collection_service
        from app.services.analysis import analyze_claims
        from app.database.database import SessionLocal
        from app.database.models import ProcessingJob
        import json
        
        start_time = time.time()
        logger.info(f"[{request_id}] Pipeline started with WebSocket progress streaming")
        
        db = SessionLocal()
        
        try:
            # Create Job Record
            job = ProcessingJob(id=request_id, status="processing")
            db.add(job)
            db.commit()
            
            # ----------------------------------------------------------------
            # [Stage 1] Preprocessing
            # ----------------------------------------------------------------
            if websocket:
                await websocket.send_json({
                    "type": "progress",
                    "stage": 1,
                    "name": "전처리",
                    "status": "processing",
                    "description": "입력 텍스트 정제, Claim 추출, Baseline 조회 중...",
                    "icon": "🔧"
                })
            
            # 구조화된 데이터 생성 (Claim, Baseline, 메타데이터 포함)
            structured_data = await preprocessing_service.clean_content(
                url=url, 
                text=text,
                request_id=request_id
            )
            cleaned_text = structured_data.get("full_text", "")
            sentences = structured_data.get("sentences", [])
            extracted_claims = structured_data.get("extracted_claims", [])
            
            if not cleaned_text:
                raise ValueError("Preprocessed text is empty.")
            
            if websocket:
                # Stage 1 완료: Claims 상세 정보 전송
                claims_detail = []
                for c in extracted_claims[:5]:  # 최대 5개
                    claims_detail.append({
                        "id": c.get("id"),
                        "text": c.get("text", "")[:100],
                        "type": c.get("claim_type", "unknown"),
                        "verifiability": c.get("verifiability", "medium"),
                        "baseline": c.get("wiki_baseline", "")[:150] if c.get("wiki_baseline") else ""
                    })
                
                await websocket.send_json({
                    "type": "progress",
                    "stage": 1,
                    "status": "completed",
                    "result": {
                        "sentences_count": len(sentences),
                        "text_length": len(cleaned_text),
                        "claims_count": len(extracted_claims),
                        "claims": claims_detail
                    }
                })
            
            # ----------------------------------------------------------------
            # [Stage 2] Query Generation
            # ----------------------------------------------------------------
            if websocket:
                await websocket.send_json({
                    "type": "progress",
                    "stage": 2,
                    "name": "쿼리 생성",
                    "status": "processing",
                    "description": "SLM을 사용하여 검색 쿼리 생성 중...",
                    "icon": "🔍"
                })
            
            # Collection service will generate queries internally
            # We'll capture them in the next stage
            
            # ----------------------------------------------------------------
            # [Stage 3] Evidence Collection
            # ----------------------------------------------------------------
            if websocket:
                await websocket.send_json({
                    "type": "progress",
                    "stage": 3,
                    "name": "증거 수집",
                    "status": "processing",
                    "description": "Naver News 및 Wikipedia 검색 중...",
                    "icon": "📚"
                })
            
            # collect_evidence에 websocket 전달하여 실시간 업데이트 가능하도록
            evidence_pack, generated_queries = await collection_service.collect_evidence_with_progress(
                structured_data, 
                websocket=websocket
            )
            
            if websocket:
                # Stage 3 완료: Evidence 상세 정보 전송
                evidence_detail = []
                for e in evidence_pack[:5]:
                    evidence_detail.append({
                        "source": e.get("source", "Unknown"),
                        "title": e.get("title", "")[:80],
                        "score": e.get("score", 0)
                    })
                
                await websocket.send_json({
                    "type": "progress",
                    "stage": 3,
                    "status": "completed",
                    "result": {
                        "evidence_count": len(evidence_pack),
                        "evidence": evidence_detail,
                        "queries": generated_queries[:6] if generated_queries else []
                    }
                })
            
            # ----------------------------------------------------------------
            # [Stage 4] Evidence Analysis
            # ----------------------------------------------------------------
            if websocket:
                await websocket.send_json({
                    "type": "progress",
                    "stage": 4,
                    "name": "증거 분석",
                    "status": "processing",
                    "description": "수집된 증거의 관련성 점수 부여 중...",
                    "icon": "⚖️"
                })
            
            # Analysis happens inside analyze_claims
            
            # ----------------------------------------------------------------
            # [Stage 5] Final Judgment
            # ----------------------------------------------------------------
            if websocket:
                await websocket.send_json({
                    "type": "progress",
                    "stage": 5,
                    "name": "최종 판단",
                    "status": "processing",
                    "description": "Verifier A/B 및 Judge를 통한 판정 중...",
                    "icon": "✅"
                })
            
            final_result = await analyze_claims(cleaned_text, evidence_pack)
            
            # Add metadata
            final_result["request_id"] = request_id
            final_result["processing_time"] = round(time.time() - start_time, 2)
            final_result["evidence_count"] = len(evidence_pack)
            final_result["evidence"] = evidence_pack
            final_result["model_used"] = model or settings.SLM_MODEL
            
            if websocket:
                await websocket.send_json({
                    "type": "progress",
                    "stage": 5,
                    "status": "completed",
                    "result": {
                        "verdict": final_result.get("verdict"),
                        "confidence": final_result.get("confidence")
                    }
                })
            
            # Update Job Record (Success)
            job.status = "completed"
            job.result = json.dumps(final_result, ensure_ascii=False)
            db.commit()
            
            logger.info(f"[{request_id}] Pipeline completed in {final_result['processing_time']}s")
            
            return final_result
            
        except Exception as e:
            logger.error(f"[{request_id}] Pipeline failed: {e}", exc_info=True)
            
            error_result = {
                "request_id": request_id,
                "verdict": "ERROR",
                "confidence": 0.0,
                "summary": "An internal error occurred during the fact-checking process.",
                "rationale": str(e),
                "evidence": [],
                "processing_time": round(time.time() - start_time, 2)
            }
            
            if 'db' in locals():
                try:
                    job.status = "failed"
                    job.result = json.dumps(error_result, ensure_ascii=False)
                    db.commit()
                except:
                    pass
            
            if websocket:
                await websocket.send_json({
                    "type": "error",
                    "message": str(e)
                })
            
            return error_result
        finally:
            if 'db' in locals():
                db.close()

# Singleton Instance
orchestrator_service = OrchestratorService()
