from fastapi import FastAPI, BackgroundTasks, Depends, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session
from app.core import security
from app.services.orchestrator import orchestrator_service
from app.database import models
from app.database.database import engine, SessionLocal
from app.core.system_metrics import SystemMetrics
import json
import asyncio

# Initialize Database Tables
models.Base.metadata.create_all(bind=engine)

app = FastAPI()

# Dependency
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

@app.post("/v1/fact-check")
async def start_fact_check(data: dict, background_tasks: BackgroundTasks):
    request_id = security.generate_uuidv7()
    safe_text = security.mask_pii(data.get('text', ''))
    model = data.get('model', None)  # Optional: user-selected model
    
    if not safe_text:
        return {"error": "Text input is required"}

    background_tasks.add_task(orchestrator_service.execute_pipeline, request_id, text=safe_text, model=model)
    
    return {"id": request_id, "status": "processing"}

@app.get("/v1/fact-check/{request_id}")
def get_fact_check_result(request_id: str, db: Session = Depends(get_db)):
    job = db.query(models.ProcessingJob).filter(models.ProcessingJob.id == request_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Result not found")
    
    result_data = json.loads(job.result) if job.result else None
    
    return {
        "id": job.id,
        "status": job.status,
        "result": result_data,
        "created_at": job.created_at
    }

@app.websocket("/ws/fact-check")
async def websocket_fact_check(websocket: WebSocket):
    """
    WebSocket endpoint for real-time fact-checking with progress updates
    """
    await websocket.accept()
    metrics_task = None
    
    try:
        # Receive request from client
        data = await websocket.receive_json()
        text = data.get("text", "")
        model = data.get("model", None)
        
        if not text:
            await websocket.send_json({
                "type": "error",
                "message": "Text input is required"
            })
            await websocket.close()
            return
        
        # Generate request ID
        request_id = security.generate_uuidv7()
        safe_text = security.mask_pii(text)
        
        # Start system metrics streaming in background
        metrics_task = asyncio.create_task(
            SystemMetrics.stream_metrics(websocket, interval=1.0)
        )
        
        # Execute pipeline with progress updates
        result = await orchestrator_service.execute_pipeline_with_progress(
            request_id=request_id,
            text=safe_text,
            model=model,
            websocket=websocket
        )
        
        # Send final result
        await websocket.send_json({
            "type": "final_result",
            "data": result
        })
        
    except WebSocketDisconnect:
        print("WebSocket disconnected")
    except Exception as e:
        print(f"WebSocket error: {e}")
        try:
            await websocket.send_json({
                "type": "error",
                "message": str(e)
            })
        except:
            pass
    finally:
        if metrics_task:
            metrics_task.cancel()
            try:
                await metrics_task
            except asyncio.CancelledError:
                pass

app.mount("/", StaticFiles(directory="app/static", html=True), name="static")
