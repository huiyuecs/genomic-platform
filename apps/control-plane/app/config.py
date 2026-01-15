"""Configuration management for Control Plane API."""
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
    s3_presign_expiry: int = 3600
    
    # API
    api_host: str = "0.0.0.0"
    api_port: int = 8000
    log_level: str = "INFO"
    pipeline_version: str = "v1.0.0"
    
    class Config:
        env_file = ".env"
        case_sensitive = False


settings = Settings()
