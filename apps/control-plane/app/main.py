"""Main FastAPI application."""
from fastapi import FastAPI, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session
from sqlalchemy import text
import time
import logging
from starlette.middleware.base import BaseHTTPMiddleware

from app.config import settings
from app.logging_setup import setup_logging
from app.db import get_db, engine
from app.routes_jobs import router as jobs_router
from app.routes_results import router as results_router

# Setup logging
setup_logging(settings.log_level)
logger = logging.getLogger(__name__)


class LoggingMiddleware(BaseHTTPMiddleware):
    """Middleware to log all HTTP requests with latency."""
    
    async def dispatch(self, request: Request, call_next):
        start_time = time.time()
        path = request.url.path
        
        # Extract job_id from path if present
        job_id = None
        if "/jobs/" in path:
            try:
                parts = path.split("/jobs/")
                if len(parts) > 1:
                    job_id_str = parts[1].split("/")[0]
                    job_id = job_id_str
            except Exception:
                pass
        
        # Process request
        response = await call_next(request)
        
        # Calculate latency
        latency_ms = int((time.time() - start_time) * 1000)
        
        # Log request
        log_extra = {
            "method": request.method,
            "path": path,
            "status_code": response.status_code,
            "latency_ms": latency_ms
        }
        if job_id:
            log_extra["job_id"] = job_id
        
        if response.status_code >= 500:
            logger.error(f"{request.method} {path} - {response.status_code}", extra=log_extra)
        elif response.status_code >= 400:
            logger.warning(f"{request.method} {path} - {response.status_code}", extra=log_extra)
        else:
            logger.info(f"{request.method} {path} - {response.status_code}", extra=log_extra)
        
        return response


# Create FastAPI app
app = FastAPI(
    title="Genomic Platform Control Plane API",
    description="API for managing genomic analysis jobs",
    version="1.0.0"
)

# Add logging middleware
app.add_middleware(LoggingMiddleware)

# Include routers
app.include_router(jobs_router)
app.include_router(results_router)


@app.get("/healthz")
def health_check():
    """
    Basic health check endpoint.
    
    Returns 200 if the service is running.
    """
    start_time = time.time()
    latency_ms = int((time.time() - start_time) * 1000)
    logger.info(
        "Health check",
        extra={"latency_ms": latency_ms}
    )
    return {"status": "healthy"}


@app.get("/readyz")
def readiness_check(db: Session = Depends(get_db)):
    """
    Readiness check endpoint that verifies database connectivity.
    
    Returns 200 if database is accessible, 503 otherwise.
    """
    start_time = time.time()
    try:
        # Test database connection
        db.execute(text("SELECT 1"))
        latency_ms = int((time.time() - start_time) * 1000)
        logger.info(
            "Readiness check passed",
            extra={"latency_ms": latency_ms}
        )
        return {"status": "ready", "database": "connected"}
    except Exception as e:
        latency_ms = int((time.time() - start_time) * 1000)
        logger.error(
            f"Readiness check failed: {e}",
            extra={"latency_ms": latency_ms},
            exc_info=True
        )
        return JSONResponse(
            status_code=503,
            content={"status": "not ready", "error": str(e)}
        )


@app.on_event("startup")
async def startup_event():
    """Initialize application on startup."""
    logger.info("Control Plane API starting up")
    # Verify database connection
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        logger.info("Database connection verified")
    except Exception as e:
        logger.error(f"Database connection failed: {e}", exc_info=True)


@app.on_event("shutdown")
async def shutdown_event():
    """Cleanup on shutdown."""
    logger.info("Control Plane API shutting down")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "app.main:app",
        host=settings.api_host,
        port=settings.api_port,
        log_config=None  # Use our custom logging
    )
