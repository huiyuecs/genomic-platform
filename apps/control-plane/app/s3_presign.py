"""S3 presigned URL generation for secure upload/download."""
import boto3
from botocore.config import Config
from botocore.exceptions import ClientError
from typing import List, Optional, Dict
from app.config import settings
from app.schemas import PresignedUrlResponse
import logging
import time

logger = logging.getLogger(__name__)

# Create S3 client with optimized configuration
s3_client = boto3.client(
    's3',
    region_name=settings.aws_region,
    aws_access_key_id=settings.aws_access_key_id,
    aws_secret_access_key=settings.aws_secret_access_key,
    config=Config(
        signature_version='s3v4',
        retries={'max_attempts': 3, 'mode': 'standard'}
    )
)


def generate_presigned_put_url(
    bucket: str,
    s3_key: str,
    expires_in: int = None,
    content_type: str = None,
    content_length: int = None,
    job_id: str = None
) -> str:
    """
    Generate a presigned PUT URL for uploading a file to S3.
    
    The presigned URL allows clients to upload files directly to S3 without
    exposing AWS credentials. The URL expires after the specified time.
    
    Args:
        bucket: S3 bucket name
        s3_key: S3 object key
        expires_in: Expiration time in seconds (defaults to config value)
        content_type: Optional content type (e.g., 'application/gzip')
        content_length: Optional content length in bytes
        job_id: Optional job ID for logging
    
    Returns:
        Presigned URL string
    
    Raises:
        ClientError: If S3 operation fails
    """
    start_time = time.time()
    expires_in = expires_in or settings.s3_presign_expiry
    
    log_extra = {"stage": "S3_PRESIGN", "operation": "PUT"}
    if job_id:
        log_extra["job_id"] = job_id
    
    try:
        # Build parameters for presigned URL
        params = {
            'Bucket': bucket,
            'Key': s3_key
        }
        
        # Add optional content type and length
        conditions = []
        if content_type:
            params['ContentType'] = content_type
            conditions.append(['eq', '$ContentType', content_type])
        
        if content_length:
            conditions.append(['content-length-range', 0, content_length])
        
        # Generate presigned URL
        url = s3_client.generate_presigned_url(
            'put_object',
            Params=params,
            ExpiresIn=expires_in
        )
        
        latency_ms = int((time.time() - start_time) * 1000)
        logger.info(
            f"Generated presigned PUT URL for s3://{bucket}/{s3_key} (expires in {expires_in}s)",
            extra={**log_extra, "latency_ms": latency_ms, "expires_in": expires_in}
        )
        
        return url
        
    except ClientError as e:
        latency_ms = int((time.time() - start_time) * 1000)
        error_code = e.response.get('Error', {}).get('Code', 'Unknown')
        logger.error(
            f"Error generating presigned PUT URL: {error_code} - {e}",
            extra={**log_extra, "latency_ms": latency_ms, "error_code": error_code},
            exc_info=True
        )
        raise
    except Exception as e:
        latency_ms = int((time.time() - start_time) * 1000)
        logger.error(
            f"Unexpected error generating presigned PUT URL: {e}",
            extra={**log_extra, "latency_ms": latency_ms},
            exc_info=True
        )
        raise


def generate_presigned_get_url(
    bucket: str,
    s3_key: str,
    expires_in: int = None,
    response_content_type: str = None,
    response_content_disposition: str = None,
    job_id: str = None
) -> str:
    """
    Generate a presigned GET URL for downloading a file from S3.
    
    The presigned URL allows clients to download files directly from S3 without
    exposing AWS credentials. The URL expires after the specified time.
    
    Args:
        bucket: S3 bucket name
        s3_key: S3 object key
        expires_in: Expiration time in seconds (defaults to config value)
        response_content_type: Optional content type override for download
        response_content_disposition: Optional content disposition (e.g., 'attachment; filename="file.gz"')
        job_id: Optional job ID for logging
    
    Returns:
        Presigned URL string
    
    Raises:
        ClientError: If S3 operation fails
    """
    start_time = time.time()
    expires_in = expires_in or settings.s3_presign_expiry
    
    log_extra = {"stage": "S3_PRESIGN", "operation": "GET"}
    if job_id:
        log_extra["job_id"] = job_id
    
    try:
        # Build parameters for presigned URL
        params = {
            'Bucket': bucket,
            'Key': s3_key
        }
        
        # Add optional response parameters
        if response_content_type:
            params['ResponseContentType'] = response_content_type
        
        if response_content_disposition:
            params['ResponseContentDisposition'] = response_content_disposition
        
        # Generate presigned URL
        url = s3_client.generate_presigned_url(
            'get_object',
            Params=params,
            ExpiresIn=expires_in
        )
        
        latency_ms = int((time.time() - start_time) * 1000)
        logger.info(
            f"Generated presigned GET URL for s3://{bucket}/{s3_key} (expires in {expires_in}s)",
            extra={**log_extra, "latency_ms": latency_ms, "expires_in": expires_in}
        )
        
        return url
        
    except ClientError as e:
        latency_ms = int((time.time() - start_time) * 1000)
        error_code = e.response.get('Error', {}).get('Code', 'Unknown')
        logger.error(
            f"Error generating presigned GET URL: {error_code} - {e}",
            extra={**log_extra, "latency_ms": latency_ms, "error_code": error_code},
            exc_info=True
        )
        raise
    except Exception as e:
        latency_ms = int((time.time() - start_time) * 1000)
        logger.error(
            f"Unexpected error generating presigned GET URL: {e}",
            extra={**log_extra, "latency_ms": latency_ms},
            exc_info=True
        )
        raise


def list_s3_objects(bucket: str, prefix: str, job_id: str = None) -> List[str]:
    """
    List all objects in S3 with the given prefix.
    
    Args:
        bucket: S3 bucket name
        prefix: S3 prefix to filter objects
        job_id: Optional job ID for logging
    
    Returns:
        List of S3 keys
    """
    start_time = time.time()
    log_extra = {"stage": "S3_LIST"}
    if job_id:
        log_extra["job_id"] = job_id
    
    try:
        all_keys = []
        continuation_token = None
        
        # Handle pagination for large result sets
        while True:
            params = {'Bucket': bucket, 'Prefix': prefix}
            if continuation_token:
                params['ContinuationToken'] = continuation_token
            
            response = s3_client.list_objects_v2(**params)
            
            if 'Contents' in response:
                all_keys.extend([obj['Key'] for obj in response['Contents']])
            
            # Check if there are more results
            if not response.get('IsTruncated', False):
                break
            
            continuation_token = response.get('NextContinuationToken')
        
        latency_ms = int((time.time() - start_time) * 1000)
        logger.info(
            f"Listed {len(all_keys)} objects from s3://{bucket}/{prefix}",
            extra={**log_extra, "latency_ms": latency_ms, "object_count": len(all_keys)}
        )
        
        return all_keys
        
    except ClientError as e:
        latency_ms = int((time.time() - start_time) * 1000)
        error_code = e.response.get('Error', {}).get('Code', 'Unknown')
        logger.error(
            f"Error listing S3 objects: {error_code} - {e}",
            extra={**log_extra, "latency_ms": latency_ms, "error_code": error_code},
            exc_info=True
        )
        return []
    except Exception as e:
        latency_ms = int((time.time() - start_time) * 1000)
        logger.error(
            f"Unexpected error listing S3 objects: {e}",
            extra={**log_extra, "latency_ms": latency_ms},
            exc_info=True
        )
        return []
