from fastapi import APIRouter, Depends
from app.schemas.base import FactCheckRequest, FactCheckResponse
from app.services.collection import CollectionService
from app.services.analysis import AnalysisService
from app.services.verification import VerificationService

router = APIRouter()

@router.post("/fact-check", response_model=FactCheckResponse)
def fact_check(
    request: FactCheckRequest,
    collector: CollectionService = Depends(CollectionService),
    analyzer: AnalysisService = Depends(AnalysisService),
    verifier: VerificationService = Depends(VerificationService)
):
    # Workflow
    info = collector.collect_info(request.text)
    analysis = analyzer.analyze(info)
    result = verifier.verify(analysis)
    
    return FactCheckResponse(
        id="sample-id",
        original_text=request.text,
        verdict=result["verdict"],
        confidence=result["confidence"],
        analysis=str(analysis)
    )


