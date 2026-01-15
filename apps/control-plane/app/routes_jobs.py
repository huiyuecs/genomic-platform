"""Job management routes."""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from sqlalchemy import desc
from typing import List
from uuid import UUID
import time
import logging

from app.db import get_db
from app.models import Job, Sample
from app.schemas import JobCreate, JobCreateResponse, JobResponse, PresignedUrlResponse
from app.s3_presign import generate_presigned_put_url
from app.config import settings

logger = logging.getLogger(__name__)
router = APIRouter()


@router.post("/v1/jobs", response_model=JobCreateResponse, status_code=status.HTTP_201_CREATED)
def create_job(
    job_data: JobCreate,
    db: Session = Depends(get_db)
):
    """
    Create a new analysis job and return presigned URLs for FASTQ upload.
    
    Creates job and sample records in the database, then generates presigned PUT URLs
    for each sample's FASTQ file upload to S3.
    """
    start_time = time.time()
    
    try:
        # Create job record
        job = Job(
            operator_email=job_data.operator_email,
            state="PENDING",
            params_json=job_data.params_json,
            pipeline_version=settings.pipeline_version
        )
        db.add(job)
        db.flush()  # Get job_id without committing
        
        # Create sample records and generate presigned URLs
        upload_urls = []
        for sample_data in job_data.samples:
            sample = Sample(
                job_id=job.job_id,
                sample_name=sample_data.sample_name,
                group_label=sample_data.group_label,
                fastq_s3_key=sample_data.fastq_s3_key,
                qc_status="PENDING"
            )
            db.add(sample)
            
            # Generate presigned PUT URL for FASTQ upload
            # FASTQ files are typically gzipped, so set content type
            presigned_url = generate_presigned_put_url(
                bucket=settings.s3_bucket_fastq,
                s3_key=sample_data.fastq_s3_key,
                expires_in=settings.s3_presign_expiry,
                content_type='application/gzip',  # FASTQ files are typically gzipped
                job_id=str(job.job_id)
            )
            
            upload_urls.append(PresignedUrlResponse(
                s3_key=sample_data.fastq_s3_key,
                presigned_url=presigned_url,
                expires_in=settings.s3_presign_expiry
            ))
        
        db.commit()
        
        latency_ms = int((time.time() - start_time) * 1000)
        logger.info(
            f"Job created successfully",
            extra={"job_id": str(job.job_id), "latency_ms": latency_ms}
        )
        
        return JobCreateResponse(
            job_id=job.job_id,
            upload_urls=upload_urls,
            message="Job created successfully. Use the presigned URLs to upload FASTQ files."
        )
        
    except Exception as e:
        db.rollback()
        latency_ms = int((time.time() - start_time) * 1000)
        logger.error(
            f"Error creating job: {e}",
            extra={"latency_ms": latency_ms},
            exc_info=True
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to create job: {str(e)}"
        )


@router.get("/v1/jobs/{job_id}", response_model=JobResponse)
def get_job(
    job_id: UUID,
    db: Session = Depends(get_db)
):
    """
    Get job status, stage, progress, and errors.
    
    Returns complete job information including all associated samples.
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
    
    # Fetch associated samples
    samples = db.query(Sample).filter(Sample.job_id == job_id).all()
    
    latency_ms = int((time.time() - start_time) * 1000)
    logger.info(
        f"Job retrieved",
        extra={"job_id": str(job_id), "stage": job.stage, "latency_ms": latency_ms}
    )
    
    job_response = JobResponse(
        job_id=job.job_id,
        operator_email=job.operator_email,
        state=job.state,
        stage=job.stage,
        progress=job.progress,
        params_json=job.params_json,
        pipeline_version=job.pipeline_version,
        results_s3_prefix=job.results_s3_prefix,
        last_error=job.last_error,
        created_at=job.created_at,
        updated_at=job.updated_at,
        samples=[SampleResponse(
            sample_id=s.sample_id,
            sample_name=s.sample_name,
            group_label=s.group_label,
            fastq_s3_key=s.fastq_s3_key,
            qc_status=s.qc_status,
            qc_attempts=s.qc_attempts
        ) for s in samples]
    )
    
    return job_response
