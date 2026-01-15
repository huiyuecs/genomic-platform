"""Results retrieval routes."""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from typing import List
from uuid import UUID
import time
import logging

from app.db import get_db
from app.models import Job
from app.schemas import ResultsPresignResponse, PresignedUrlResponse
from app.s3_presign import generate_presigned_get_url, list_s3_objects
from app.config import settings

logger = logging.getLogger(__name__)
router = APIRouter()


@router.get("/v1/jobs/{job_id}/results/presign", response_model=ResultsPresignResponse)
def get_results_presigned_urls(
    job_id: UUID,
    db: Session = Depends(get_db)
):
    """
    Get presigned GET URLs for downloading final analysis results.
    
    Returns presigned URLs for all result artifacts stored in S3 for this job.
    """
    start_time = time.time()
    
    job = db.query(Job).filter(Job.job_id == job_id).first()
    if not job:
        latency_ms = int((time.time() - start_time) * 1000)
        logger.warning(
            f"Job not found",
            extra={"job_id": str(job_id), "latency_ms": latency_ms}
        )
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Job not found"
        )
    
    if job.state != "SUCCEEDED":
        latency_ms = int((time.time() - start_time) * 1000)
        logger.warning(
            f"Job not completed",
            extra={"job_id": str(job_id), "state": job.state, "latency_ms": latency_ms}
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Job is not completed. Current state: {job.state}"
        )
    
    if not job.results_s3_prefix:
        latency_ms = int((time.time() - start_time) * 1000)
        logger.warning(
            f"Job has no results prefix",
            extra={"job_id": str(job_id), "latency_ms": latency_ms}
        )
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Results not found for this job"
        )
    
    # List all objects in the results prefix
    s3_keys = list_s3_objects(
        bucket=settings.s3_bucket_results,
        prefix=job.results_s3_prefix,
        job_id=str(job_id)
    )
    
    if not s3_keys:
        latency_ms = int((time.time() - start_time) * 1000)
        logger.warning(
            f"No result objects found",
            extra={"job_id": str(job_id), "prefix": job.results_s3_prefix, "latency_ms": latency_ms}
        )
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No result files found"
        )
    
    # Generate presigned URLs for each result file
    presigned_urls = []
    for s3_key in s3_keys:
        # Determine content type based on file extension
        content_type = None
        content_disposition = None
        if s3_key.endswith('.tar.gz') or s3_key.endswith('.tgz'):
            content_type = 'application/gzip'
            content_disposition = f'attachment; filename="{s3_key.split("/")[-1]}"'
        elif s3_key.endswith('.txt') or s3_key.endswith('.tsv'):
            content_type = 'text/plain'
        elif s3_key.endswith('.json'):
            content_type = 'application/json'
        
        presigned_url = generate_presigned_get_url(
            bucket=settings.s3_bucket_results,
            s3_key=s3_key,
            expires_in=settings.s3_presign_expiry,
            response_content_type=content_type,
            response_content_disposition=content_disposition,
            job_id=str(job_id)
        )
        presigned_urls.append(PresignedUrlResponse(
            s3_key=s3_key,
            presigned_url=presigned_url,
            expires_in=settings.s3_presign_expiry
        ))
    
    latency_ms = int((time.time() - start_time) * 1000)
    logger.info(
        f"Results presigned URLs generated",
        extra={"job_id": str(job_id), "file_count": len(presigned_urls), "latency_ms": latency_ms}
    )
    
    return ResultsPresignResponse(
        job_id=job_id,
        presigned_urls=presigned_urls,
        expires_in=settings.s3_presign_expiry
    )
