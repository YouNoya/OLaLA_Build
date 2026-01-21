from fastapi import FastAPI, BackgroundTasks
from app.core import security
from app.services import collection, analysis, verification
from app.services.preprocessing import preprocessing_service
from app.database import models
from app.database.database import engine

# Initialize Database Tables
models.Base.metadata.create_all(bind=engine)

app = FastAPI()

@app.post("/v1/fact-check")
async def start_fact_check(data: dict, background_tasks: BackgroundTasks):
    # Stage 1: 보안 처리 및 ID 부여
    request_id = security.generate_uuidv7()
    safe_text = security.mask_pii(data['text'])
    
    # 백그라운드에서 전체 파이프라인 실행
    background_tasks.add_task(fact_check_pipeline, request_id, safe_text)
    
    return {"id": request_id, "status": "processing"}


async def fact_check_pipeline(request_id: str, content: str):
    # [Stage 1] 입력 데이터 정제
    try:
        cleaned_content = await preprocessing_service.clean_content(text=content)
    except Exception as e:
        print(f"Preprocessing failed for {request_id}: {e}")
        return

    # [Stage 2] 검증 가능성 판단
    verifiability = await verification.assess_verifiability(cleaned_content)
    if not verifiability.get('verifiable'):
        print(f"Unverifiable request {request_id}: {verifiability.get('reason')}")
        # 검증 불가 시 조기 종료 (Audit Log에 기록하는 것이 좋음 - 여기선 생략)
        return

    # 0. Evidence Collection
    evidence = await collection.collection_service.collect_evidence(cleaned_content)

    # 1. 추론계층 호출 (Inference)
    inference_result = await analysis.analyze_claims(cleaned_content, evidence) [cite: 1039, 1303-1304]
    
    # 2. 판단계층 호출 (Judgment)
    final_decision = await verification.verify_analysis(inference_result) [cite: 1147, 1301-1302]
    
    # 3. 배포 게이트 체크 및 재작업 판단 [cite: 183, 1356]
    if final_decision['confidence'] < 0.85: # 임계치 미달 시 [cite: 183]
        # 재작업(Rework) 로직 가동
        return await retry_pipeline(request_id, content, feedback=final_decision['feedback'])
    
    # 4. 최종 결과 저장 (Stage 4 감사 로그) [cite: 73, 1360]
    await save_audit_log(request_id, final_decision)