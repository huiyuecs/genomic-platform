"""AWS SES email notification service."""
import boto3
from botocore.exceptions import ClientError
from botocore.config import Config
import logging
import time
from typing import Optional, List
from worker.config import settings

logger = logging.getLogger(__name__)

# Create SES client with optimized configuration
ses_client = boto3.client(
    'ses',
    region_name=settings.ses_region,
    aws_access_key_id=settings.aws_access_key_id,
    aws_secret_access_key=settings.aws_secret_access_key,
    config=Config(
        region_name=settings.ses_region,
        retries={'max_attempts': 3, 'mode': 'standard'}
    )
)


def send_job_completion_email(
    operator_email: str,
    job_id: str,
    status: str,
    error: str = None,
    api_base_url: str = None,
    job_details: dict = None
) -> bool:
    """
    Send email notification about job completion via AWS SES.
    
    Args:
        operator_email: Email address of the operator
        job_id: Job identifier
        status: Job status (SUCCEEDED or FAILED)
        error: Error message if status is FAILED
        api_base_url: Optional base URL for API endpoints (for links in email)
        job_details: Optional dictionary with additional job information
    
    Returns:
        True if email sent successfully, False otherwise
    """
    start_time = time.time()
    log_extra = {"job_id": job_id, "stage": "SES_NOTIFICATION", "status": status}
    
    try:
        # Build API URLs if base URL provided
        api_base = api_base_url or "https://api.example.com"  # Default fallback
        job_status_url = f"{api_base}/v1/jobs/{job_id}"
        results_url = f"{api_base}/v1/jobs/{job_id}/results/presign"
        
        subject = f"Genomic Analysis Job {status}: {job_id}"
        
        if status == "SUCCEEDED":
            # Build success email content
            pipeline_version = job_details.get('pipeline_version', 'N/A') if job_details else 'N/A'
            sample_count = job_details.get('sample_count', 'N/A') if job_details else 'N/A'
            
            body_text = f"""
Your genomic analysis job has completed successfully.

Job ID: {job_id}
Status: {status}
Pipeline Version: {pipeline_version}
Samples Processed: {sample_count}

You can now retrieve the results using the API:
- View job status: {job_status_url}
- Download results: {results_url}

Or use the API endpoint:
GET /v1/jobs/{job_id}/results/presign
"""
            body_html = f"""
<!DOCTYPE html>
<html>
<head>
    <style>
        body {{ font-family: Arial, sans-serif; line-height: 1.6; color: #333; }}
        .container {{ max-width: 600px; margin: 0 auto; padding: 20px; }}
        .header {{ background-color: #4CAF50; color: white; padding: 20px; text-align: center; }}
        .content {{ padding: 20px; background-color: #f9f9f9; }}
        .info {{ background-color: white; padding: 15px; margin: 10px 0; border-left: 4px solid #4CAF50; }}
        .button {{ display: inline-block; padding: 10px 20px; background-color: #4CAF50; color: white; text-decoration: none; border-radius: 5px; margin: 10px 5px; }}
        .footer {{ text-align: center; padding: 20px; color: #666; font-size: 12px; }}
    </style>
</head>
<body>
    <div class="container">
        <div class="header">
            <h1>Job Completed Successfully</h1>
        </div>
        <div class="content">
            <p>Your genomic analysis job has completed successfully.</p>
            <div class="info">
                <p><strong>Job ID:</strong> {job_id}</p>
                <p><strong>Status:</strong> {status}</p>
                <p><strong>Pipeline Version:</strong> {pipeline_version}</p>
                <p><strong>Samples Processed:</strong> {sample_count}</p>
            </div>
            <p>You can now retrieve the results:</p>
            <a href="{job_status_url}" class="button">View Job Status</a>
            <a href="{results_url}" class="button">Download Results</a>
        </div>
        <div class="footer">
            <p>This is an automated notification from the Genomic Platform.</p>
        </div>
    </div>
</body>
</html>
"""
        else:
            # Build failure email content
            error_msg = error or 'Unknown error'
            stage = job_details.get('stage', 'N/A') if job_details else 'N/A'
            
            body_text = f"""
Your genomic analysis job has failed.

Job ID: {job_id}
Status: {status}
Stage: {stage}
Error: {error_msg}

Please check the job status for more details:
{job_status_url}

Or use the API endpoint:
GET /v1/jobs/{job_id}
"""
            body_html = f"""
<!DOCTYPE html>
<html>
<head>
    <style>
        body {{ font-family: Arial, sans-serif; line-height: 1.6; color: #333; }}
        .container {{ max-width: 600px; margin: 0 auto; padding: 20px; }}
        .header {{ background-color: #f44336; color: white; padding: 20px; text-align: center; }}
        .content {{ padding: 20px; background-color: #f9f9f9; }}
        .error {{ background-color: white; padding: 15px; margin: 10px 0; border-left: 4px solid #f44336; }}
        .error-box {{ background-color: #ffebee; padding: 15px; margin: 10px 0; border-radius: 5px; }}
        .button {{ display: inline-block; padding: 10px 20px; background-color: #2196F3; color: white; text-decoration: none; border-radius: 5px; margin: 10px 5px; }}
        .footer {{ text-align: center; padding: 20px; color: #666; font-size: 12px; }}
    </style>
</head>
<body>
    <div class="container">
        <div class="header">
            <h1>Job Failed</h1>
        </div>
        <div class="content">
            <p>Your genomic analysis job has failed.</p>
            <div class="error">
                <p><strong>Job ID:</strong> {job_id}</p>
                <p><strong>Status:</strong> {status}</p>
                <p><strong>Stage:</strong> {stage}</p>
            </div>
            <div class="error-box">
                <p><strong>Error Details:</strong></p>
                <p>{error_msg}</p>
            </div>
            <p>Please check the job status for more details:</p>
            <a href="{job_status_url}" class="button">View Job Status</a>
        </div>
        <div class="footer">
            <p>This is an automated notification from the Genomic Platform.</p>
            <p>If you need assistance, please contact support with the Job ID above.</p>
        </div>
    </div>
</body>
</html>
"""
        
        # Validate email address format (basic check)
        if '@' not in operator_email or '.' not in operator_email.split('@')[1]:
            logger.warning(
                f"Invalid email address format: {operator_email}",
                extra=log_extra
            )
            return False
        
        # Send email via SES
        response = ses_client.send_email(
            Source=settings.ses_from_email,
            Destination={'ToAddresses': [operator_email]},
            Message={
                'Subject': {'Data': subject, 'Charset': 'UTF-8'},
                'Body': {
                    'Text': {'Data': body_text, 'Charset': 'UTF-8'},
                    'Html': {'Data': body_html, 'Charset': 'UTF-8'}
                }
            }
        )
        
        latency_ms = int((time.time() - start_time) * 1000)
        message_id = response.get('MessageId', 'Unknown')
        
        logger.info(
            f"Email sent successfully to {operator_email}",
            extra={**log_extra, "latency_ms": latency_ms, "message_id": message_id, "recipient": operator_email}
        )
        return True
        
    except ClientError as e:
        latency_ms = int((time.time() - start_time) * 1000)
        error_code = e.response.get('Error', {}).get('Code', 'Unknown')
        error_message = e.response.get('Error', {}).get('Message', str(e))
        
        logger.error(
            f"Error sending email to {operator_email}: {error_code} - {error_message}",
            extra={**log_extra, "latency_ms": latency_ms, "error_code": error_code},
            exc_info=True
        )
        return False
    except Exception as e:
        latency_ms = int((time.time() - start_time) * 1000)
        logger.error(
            f"Unexpected error sending email: {e}",
            extra={**log_extra, "latency_ms": latency_ms},
            exc_info=True
        )
        return False
