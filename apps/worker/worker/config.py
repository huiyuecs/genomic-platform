"""Configuration management for Worker service."""
from pydantic_settings import BaseSettings
from typing import Optional


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""
    
    # Database
    database_url: str = "postgresql://postgres:postgres@localhost:5432/genomic_db"
    db_host: str = "localhost"
    db_port: int = 5432
    db_name: str = "genomic_db"
    db_user: str = "postgres"
    db_password: str = "postgres"
    
    # AWS
    aws_region: str = "us-east-1"
    aws_access_key_id: Optional[str] = None
    aws_secret_access_key: Optional[str] = None
    
    # S3
    s3_bucket_fastq: str = "genomic-platform-fastq"
    s3_bucket_results: str = "genomic-platform-results"
    
    # AWS SES
    ses_region: str = "us-east-1"
    ses_from_email: str = "noreply@example.com"
    
    # Worker
    worker_poll_interval: int = 5
    worker_workspace_root: str = "/work"
    pipeline_version: str = "v1.0.0"
    log_level: str = "INFO"
    
    class Config:
        env_file = ".env"
        case_sensitive = False


settings = Settings()
