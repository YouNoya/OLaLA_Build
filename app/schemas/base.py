from pydantic import BaseModel
from typing import Optional

class FactCheckRequest(BaseModel):
    text: str

class FactCheckResponse(BaseModel):
    id: str
    original_text: str
    verdict: str
    confidence: float
    analysis: str
