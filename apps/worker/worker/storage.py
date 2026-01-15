"""S3 storage operations for downloading and uploading files."""
import boto3
from botocore.exceptions import ClientError
from botocore.config import Config
from pathlib import Path
import logging
from worker.config import settings

logger = logging.getLogger(__name__)

# Create S3 client
s3_client = boto3.client(
    's3',
    region_name=settings.aws_region,
    aws_access_key_id=settings.aws_access_key_id,
    aws_secret_access_key=settings.aws_secret_access_key,
    config=Config(signature_version='s3v4')
)


def download_from_s3(bucket: str, s3_key: str, local_path: Path, job_id: str = None) -> None:
    """
    Download a file from S3 to local filesystem.
    
    Args:
        bucket: S3 bucket name
        s3_key: S3 object key
        local_path: Local file path to save to
        job_id: Optional job ID for logging
    """
    try:
        local_path.parent.mkdir(parents=True, exist_ok=True)
        
        # Log download start
        log_extra = {"stage": "DOWNLOAD"}
        if job_id:
            log_extra["job_id"] = job_id
        logger.info(f"Downloading {s3_key} from s3://{bucket}", extra=log_extra)
        
        s3_client.download_file(bucket, s3_key, str(local_path))
        
        # Log download completion with file size
        file_size_mb = local_path.stat().st_size / (1024 * 1024)
        logger.info(
            f"Downloaded {s3_key} to {local_path} ({file_size_mb:.2f}MB)",
            extra=log_extra
        )
    except ClientError as e:
        logger.error(
            f"Error downloading {s3_key}: {e}",
            extra={"job_id": job_id, "stage": "DOWNLOAD"},
            exc_info=True
        )
        raise


def upload_to_s3(local_path: Path, bucket: str, s3_key: str, job_id: str = None) -> None:
    """
    Upload a file from local filesystem to S3.
    
    Args:
        local_path: Local file path to upload
        bucket: S3 bucket name
        s3_key: S3 object key
        job_id: Optional job ID for logging
    """
    try:
        if not local_path.exists():
            raise FileNotFoundError(f"Local file not found: {local_path}")
        
        file_size_mb = local_path.stat().st_size / (1024 * 1024)
        log_extra = {"stage": "UPLOAD"}
        if job_id:
            log_extra["job_id"] = job_id
        
        logger.info(
            f"Uploading {local_path.name} to s3://{bucket}/{s3_key} ({file_size_mb:.2f}MB)",
            extra=log_extra
        )
        
        s3_client.upload_file(str(local_path), bucket, s3_key)
        
        logger.info(
            f"Uploaded {local_path.name} to s3://{bucket}/{s3_key}",
            extra=log_extra
        )
    except (ClientError, FileNotFoundError) as e:
        logger.error(
            f"Error uploading {local_path}: {e}",
            extra={"job_id": job_id, "stage": "UPLOAD"},
            exc_info=True
        )
        raise


def upload_directory_to_s3(local_dir: Path, bucket: str, s3_prefix: str, job_id: str = None) -> list:
    """
    Upload all files in a directory to S3 with a common prefix.
    
    Args:
        local_dir: Local directory path
        bucket: S3 bucket name
        s3_prefix: S3 prefix for all uploaded files
        job_id: Optional job ID for logging
    
    Returns:
        List of uploaded S3 keys
    """
    uploaded_keys = []
    try:
        # Count files first for logging
        files_to_upload = [f for f in local_dir.rglob("*") if f.is_file()]
        total_files = len(files_to_upload)
        
        log_extra = {"stage": "UPLOAD", "file_count": total_files}
        if job_id:
            log_extra["job_id"] = job_id
        
        logger.info(
            f"Uploading {total_files} files from {local_dir} to s3://{bucket}/{s3_prefix}",
            extra=log_extra
        )
        
        for file_path in files_to_upload:
            relative_path = file_path.relative_to(local_dir)
            s3_key = f"{s3_prefix}/{relative_path}"
            upload_to_s3(file_path, bucket, s3_key, job_id)
            uploaded_keys.append(s3_key)
        
        logger.info(
            f"Successfully uploaded {len(uploaded_keys)} files to s3://{bucket}/{s3_prefix}",
            extra=log_extra
        )
        
        return uploaded_keys
    except Exception as e:
        logger.error(
            f"Error uploading directory {local_dir}: {e}",
            extra={"job_id": job_id, "stage": "UPLOAD"},
            exc_info=True
        )
        raise
