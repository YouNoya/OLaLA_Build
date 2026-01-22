"""
System Metrics Monitoring Module
Provides real-time CPU and RAM usage metrics for the demo dashboard
"""
import psutil
import asyncio
from typing import Dict
from fastapi import WebSocket


class SystemMetrics:
    """System resource monitoring utility"""
    
    @staticmethod
    def get_current_metrics() -> Dict[str, float]:
        """
        Get current system metrics
        
        Returns:
            Dict with cpu_percent, ram_used_mb, ram_total_mb, ram_percent
        """
        memory = psutil.virtual_memory()
        
        return {
            "cpu_percent": psutil.cpu_percent(interval=0.1),
            "ram_used_mb": round(memory.used / (1024**2), 2),
            "ram_total_mb": round(memory.total / (1024**2), 2),
            "ram_percent": round(memory.percent, 2)
        }
    
    @staticmethod
    async def stream_metrics(websocket: WebSocket, interval: float = 1.0):
        """
        Stream system metrics to WebSocket client
        
        Args:
            websocket: FastAPI WebSocket connection
            interval: Update interval in seconds (default: 1.0)
        """
        try:
            while True:
                metrics = SystemMetrics.get_current_metrics()
                await websocket.send_json({
                    "type": "metrics",
                    "data": metrics
                })
                await asyncio.sleep(interval)
        except asyncio.CancelledError:
            # Task was cancelled, clean exit
            pass
        except Exception as e:
            print(f"Metrics streaming error: {e}")
