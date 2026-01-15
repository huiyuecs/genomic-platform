"""Pydantic schemas for API request/response validation."""
from pydantic import BaseModel, EmailStr, Field
from typing import List, Optional, Dict, Any
from uuid import UUID
from datetime import datetime


class SampleCreate(BaseModel):
    """Schema for creating a sample."""
    sample_name: str = Field(..., description="Name of the sample")
    group_label: str = Field(..., description="Group label (e.g., 'control' or 'treatment')")
    fastq_s3_key: str = Field(..., description="S3 key for FASTQ file")


class JobCreate(BaseModel):
    """Schema for creating a job."""
    operator_email: EmailStr = Field(..., description="Email of the operator")
    samples: List[SampleCreate] = Field(..., min_items=1, description="List of samples")
    params_json: Optional[Dict[str, Any]] = Field(None, description="Additional parameters")


class PresignedUrlResponse(BaseModel):
    """Schema for presigned URL response."""
    s3_key: str
    presigned_url: str
    expires_in: int


class JobCreateResponse(BaseModel):
    """Schema for job creation response."""
    job_id: UUID
    upload_urls: List[PresignedUrlResponse]
    message: str


class SampleResponse(BaseModel):
    """Schema for sample response."""
    sample_id: UUID
    sample_name: str
    group_label: str
    fastq_s3_key: str
    qc_status: str
    qc_attempts: int
    
    class Config:
        from_attributes = True


class JobResponse(BaseModel):
    """Schema for job status response."""
    job_id: UUID
    operator_email: str
    state: str
    stage: Optional[str]
    progress: int
    params_json: Optional[Dict[str, Any]]
    pipeline_version: Optional[str]
    results_s3_prefix: Optional[str]
    last_error: Optional[str]
    created_at: datetime
    updated_at: datetime
    samples: List[SampleResponse] = []
    
    class Config:
        from_attributes = True


class ResultsPresignResponse(BaseModel):
    """Schema for results presigned URLs response."""
    job_id: UUID
    presigned_urls: List[PresignedUrlResponse]
    expires_in: int
