"""SQLAlchemy database models."""
from sqlalchemy import Column, String, Integer, Text, DateTime, ForeignKey, JSON
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.sql import func
from app.db import Base
import uuid


class Job(Base):
    """Job model representing an analysis job."""
    __tablename__ = "jobs"
    
    job_id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    operator_email = Column(Text, nullable=False)
    state = Column(String(50), nullable=False, default="PENDING")
    stage = Column(String(50))
    progress = Column(Integer, default=0)
    params_json = Column(JSONB)
    pipeline_version = Column(String(50))
    results_s3_prefix = Column(Text)
    last_error = Column(Text)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class Sample(Base):
    """Sample model representing a sample within a job."""
    __tablename__ = "samples"
    
    sample_id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    job_id = Column(UUID(as_uuid=True), ForeignKey("jobs.job_id", ondelete="CASCADE"), nullable=False)
    sample_name = Column(Text, nullable=False)
    group_label = Column(Text, nullable=False)
    fastq_s3_key = Column(Text, nullable=False)
    qc_status = Column(String(50), default="PENDING")
    qc_attempts = Column(Integer, default=0)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
