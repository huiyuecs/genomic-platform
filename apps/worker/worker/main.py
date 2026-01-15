"""Main worker service that processes genomic analysis jobs."""
import time
import shutil
import signal
import sys
from pathlib import Path
from sqlalchemy.orm import Session
from sqlalchemy import and_
from uuid import UUID
import logging
from typing import Optional

from worker.config import settings
from worker.logging_setup import setup_logging
from worker.db import SessionLocal
from worker.storage import download_from_s3, upload_directory_to_s3, upload_to_s3
from worker.notifier_ses import send_job_completion_email
from worker.pipeline_runner import (
    run_qc, run_mapping, run_counting, run_differential_expression,
    run_package, cleanup_bam_files, MAX_QC_RETRIES
)

# Import models (we'll need to define them or import from a shared module)
# For now, we'll use raw SQL or define models here
from sqlalchemy import Column, String, Integer, Text, DateTime, ForeignKey
from sqlalchemy.dialects.postgresql import UUID as PGUUID, JSONB
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.sql import func
import uuid

Base = declarative_base()


class Job(Base):
    """Job model."""
    __tablename__ = "jobs"
    job_id = Column(PGUUID(as_uuid=True), primary_key=True)
    operator_email = Column(Text, nullable=False)
    state = Column(String(50), nullable=False)
    stage = Column(String(50))
    progress = Column(Integer, default=0)
    params_json = Column(JSONB)
    pipeline_version = Column(String(50))
    results_s3_prefix = Column(Text)
    last_error = Column(Text)
    created_at = Column(DateTime(timezone=True))
    updated_at = Column(DateTime(timezone=True))


class Sample(Base):
    """Sample model."""
    __tablename__ = "samples"
    sample_id = Column(PGUUID(as_uuid=True), primary_key=True)
    job_id = Column(PGUUID(as_uuid=True), ForeignKey("jobs.job_id"), nullable=False)
    sample_name = Column(Text, nullable=False)
    group_label = Column(Text, nullable=False)
    fastq_s3_key = Column(Text, nullable=False)
    qc_status = Column(String(50))
    qc_attempts = Column(Integer, default=0)


# Setup logging
setup_logging(settings.log_level)
logger = logging.getLogger(__name__)

# Global flag for graceful shutdown
shutdown_requested = False
current_job_id: Optional[str] = None


def fetch_pending_job(db: Session) -> Optional[Job]:
    """
    Fetch a PENDING job from the database.
    
    Also handles recovery of RUNNING jobs that may have been interrupted
    by checking for jobs that have been RUNNING for too long.
    """
    # First, try to fetch a PENDING job
    job = db.query(Job).filter(Job.state == "PENDING").order_by(Job.created_at).first()
    
    if job:
        return job
    
    # If no PENDING jobs, check for stale RUNNING jobs (recovery mechanism)
    # Jobs that have been RUNNING for more than 1 hour are considered stale
    from sqlalchemy import func, text
    stale_threshold = func.now() - text("INTERVAL '1 hour'")
    stale_job = db.query(Job).filter(
        Job.state == "RUNNING",
        Job.updated_at < stale_threshold
    ).order_by(Job.updated_at).first()
    
    if stale_job:
        logger.warning(
            f"Found stale RUNNING job, resetting to PENDING",
            extra={"job_id": str(stale_job.job_id), "stage": "RECOVERY"}
        )
        stale_job.state = "PENDING"
        stale_job.stage = None
        stale_job.progress = 0
        stale_job.last_error = "Job was reset due to stale state"
        db.commit()
        return stale_job
    
    return None


def update_job_state(db: Session, job_id: UUID, state: str, stage: str = None, progress: int = None, error: str = None):
    """Update job state and other fields."""
    job = db.query(Job).filter(Job.job_id == job_id).first()
    if job:
        job.state = state
        if stage is not None:
            job.stage = stage
        if progress is not None:
            job.progress = progress
        if error is not None:
            job.last_error = error
        db.commit()
        logger.info(f"Updated job state: {state}", extra={"job_id": str(job_id), "stage": stage})


def update_sample_qc_status(db: Session, sample_id: UUID, qc_status: str, qc_attempts: int):
    """Update sample QC status and attempts."""
    sample = db.query(Sample).filter(Sample.sample_id == sample_id).first()
    if sample:
        sample.qc_status = qc_status
        sample.qc_attempts = qc_attempts
        db.commit()


def ensure_workspace_clean(workspace: Path, job_id: str) -> None:
    """
    Ensure workspace is clean before starting job processing.
    
    Args:
        workspace: Workspace directory path
        job_id: Job ID for logging
    """
    if workspace.exists():
        logger.warning(
            f"Workspace already exists, cleaning up",
            extra={"job_id": job_id, "stage": "CLEANUP"}
        )
        try:
            shutil.rmtree(workspace)
        except Exception as e:
            logger.error(
                f"Failed to clean existing workspace: {e}",
                extra={"job_id": job_id, "stage": "CLEANUP"}
            )
            raise
    
    workspace.mkdir(parents=True, exist_ok=True)
    logger.info(
        f"Workspace created: {workspace}",
        extra={"job_id": job_id, "stage": "INIT"}
    )


def process_job(job: Job, db: Session) -> bool:
    """
    Process a single job through all pipeline stages.
    
    Pipeline stages:
    1. INITIALIZING - Setup workspace
    2. DOWNLOADING - Download FASTQ files from S3
    3. QC - Quality control with retries (max 3 per sample)
    4. MAPPING - Align reads to reference genome
    5. COUNTING - Count reads per gene
    6. CLEANUP_BAM - Delete BAM files after counting
    7. DE - Differential expression analysis
    8. PACKAGE - Package final results
    9. UPLOADING - Upload results to S3
    10. COMPLETE - Mark job as succeeded
    
    Returns:
        True if job succeeded, False if failed
    """
    global current_job_id
    job_id = str(job.job_id)
    current_job_id = job_id
    workspace = Path(settings.worker_workspace_root) / job_id
    
    try:
        logger.info(f"Starting job processing", extra={"job_id": job_id, "stage": "INIT"})
        
        # Update job state to RUNNING
        update_job_state(db, job.job_id, "RUNNING", "INITIALIZING", 0)
        
        # Ensure workspace is clean
        ensure_workspace_clean(workspace, job_id)
        
        # Fetch samples for this job
        samples = db.query(Sample).filter(Sample.job_id == job.job_id).all()
        if not samples:
            raise ValueError("No samples found for job")
        
        logger.info(
            f"Found {len(samples)} samples",
            extra={"job_id": job_id, "stage": "INIT", "sample_count": len(samples)}
        )
        
        # Stage 1: Download FASTQ files
        update_job_state(db, job.job_id, "RUNNING", "DOWNLOADING", 10)
        fastq_dir = workspace / "fastq"
        fastq_dir.mkdir(exist_ok=True)
        
        for sample in samples:
            fastq_path = fastq_dir / f"{sample.sample_name}.fastq.gz"
            logger.info(f"Downloading FASTQ for {sample.sample_name}", extra={"job_id": job_id, "stage": "DOWNLOAD"})
            download_from_s3(
                bucket=settings.s3_bucket_fastq,
                s3_key=sample.fastq_s3_key,
                local_path=fastq_path,
                job_id=job_id
            )
        
        # Stage 2: QC with retries
        update_job_state(db, job.job_id, "RUNNING", "QC", 20)
        qc_dir = workspace / "qc"
        qc_passed_samples = []
        
        for sample in samples:
            fastq_path = fastq_dir / f"{sample.sample_name}.fastq.gz"
            qc_attempts = sample.qc_attempts or 0
            qc_passed = False
            
            while qc_attempts < MAX_QC_RETRIES and not qc_passed:
                qc_attempts += 1
                update_sample_qc_status(db, sample.sample_id, "RETRYING", qc_attempts)
                
                logger.info(
                    f"Running QC attempt {qc_attempts} for {sample.sample_name}",
                    extra={"job_id": job_id, "stage": "QC"}
                )
                
                qc_passed = run_qc(fastq_path, qc_dir / sample.sample_name, job_id, sample.sample_name)
                
                if qc_passed:
                    update_sample_qc_status(db, sample.sample_id, "PASSED", qc_attempts)
                    qc_passed_samples.append(sample)
                    logger.info(f"QC passed for {sample.sample_name}", extra={"job_id": job_id, "stage": "QC"})
                else:
                    logger.warning(
                        f"QC failed for {sample.sample_name} (attempt {qc_attempts}/{MAX_QC_RETRIES})",
                        extra={"job_id": job_id, "stage": "QC"}
                    )
            
            if not qc_passed:
                update_sample_qc_status(db, sample.sample_id, "FAILED", qc_attempts)
                logger.error(
                    f"QC failed after {MAX_QC_RETRIES} attempts for {sample.sample_name}",
                    extra={"job_id": job_id, "stage": "QC"}
                )
        
        if not qc_passed_samples:
            raise ValueError("All samples failed QC")
        
        # Stage 3: Mapping
        update_job_state(db, job.job_id, "RUNNING", "MAPPING", 40)
        mapping_dir = workspace / "mapping"
        bam_files = {}
        
        # Mock reference genome (in production, download from S3 or use cached reference)
        reference_path = workspace / "reference.fa"
        reference_path.write_text(">chr1\nATCGATCGATCG\n")  # Mock reference
        
        for sample in qc_passed_samples:
            fastq_path = fastq_dir / f"{sample.sample_name}.fastq.gz"
            bam_path = run_mapping(fastq_path, reference_path, mapping_dir / sample.sample_name, job_id, sample.sample_name)
            bam_files[sample.sample_id] = bam_path
        
        # Stage 4: Counting
        update_job_state(db, job.job_id, "RUNNING", "COUNTING", 60)
        counting_dir = workspace / "counting"
        count_files = []
        
        for sample in qc_passed_samples:
            bam_path = bam_files[sample.sample_id]
            count_path = run_counting(bam_path, counting_dir / sample.sample_name, job_id, sample.sample_name)
            count_files.append(count_path)
        
        # Stage 4.5: Cleanup BAM files after counting
        update_job_state(db, job.job_id, "RUNNING", "CLEANUP_BAM", 65)
        cleanup_bam_files(workspace, job_id)
        
        # Stage 5: Differential Expression
        update_job_state(db, job.job_id, "RUNNING", "DE", 80)
        de_dir = workspace / "de"
        groups = {s.sample_name: s.group_label for s in qc_passed_samples}
        de_results = run_differential_expression(count_files, de_dir, job_id, groups)
        
        # Create results directory structure before packaging
        results_dir = workspace / "results"
        results_dir.mkdir(exist_ok=True)
        
        # Copy all final outputs to results directory
        shutil.copytree(qc_dir, results_dir / "qc", dirs_exist_ok=True)
        shutil.copytree(counting_dir, results_dir / "counting", dirs_exist_ok=True)
        shutil.copytree(de_dir, results_dir / "de", dirs_exist_ok=True)
        
        # Stage 6: Package results
        update_job_state(db, job.job_id, "RUNNING", "PACKAGE", 90)
        package_dir = workspace / "package"
        results_package = run_package(results_dir, package_dir, job_id)
        
        # Copy package to results directory
        shutil.copy2(results_package, results_dir / results_package.name)
        
        # Stage 7: Upload results to S3
        update_job_state(db, job.job_id, "RUNNING", "UPLOADING", 95)
        s3_prefix = f"results/{job_id}"
        uploaded_keys = upload_directory_to_s3(
            results_dir,
            settings.s3_bucket_results,
            s3_prefix,
            job_id=job_id
        )
        
        # Update job with results prefix
        job.results_s3_prefix = s3_prefix
        job.pipeline_version = settings.pipeline_version
        db.commit()
        
        # Stage 8: Mark as succeeded
        update_job_state(db, job.job_id, "SUCCEEDED", "COMPLETE", 100)
        
        logger.info(f"Job completed successfully", extra={"job_id": job_id, "stage": "COMPLETE"})
        return True
        
    except Exception as e:
        error_msg = str(e)
        logger.error(
            f"Job processing failed: {error_msg}",
            extra={"job_id": job_id, "stage": "ERROR"},
            exc_info=True
        )
        update_job_state(db, job.job_id, "FAILED", "ERROR", None, error_msg)
        return False
        
    finally:
        # Always cleanup workspace, even on failure
        cleanup_workspace(workspace, job_id)
        current_job_id = None


def cleanup_workspace(workspace: Path, job_id: str) -> None:
    """
    Clean up workspace directory after job completion or failure.
    
    Args:
        workspace: Workspace directory path
        job_id: Job ID for logging
    """
    try:
        if workspace.exists():
            # Calculate workspace size before deletion for logging
            total_size = sum(f.stat().st_size for f in workspace.rglob('*') if f.is_file())
            size_mb = total_size / (1024 * 1024)
            
            shutil.rmtree(workspace)
            logger.info(
                f"Workspace cleaned up (freed {size_mb:.2f}MB)",
                extra={"job_id": job_id, "stage": "CLEANUP", "size_mb": size_mb}
            )
        else:
            logger.debug(
                f"Workspace does not exist, nothing to clean",
                extra={"job_id": job_id, "stage": "CLEANUP"}
            )
    except Exception as e:
        logger.error(
            f"Failed to cleanup workspace: {e}",
            extra={"job_id": job_id, "stage": "CLEANUP"},
            exc_info=True
        )


def signal_handler(signum, frame):
    """Handle shutdown signals gracefully."""
    global shutdown_requested, current_job_id
    logger.info(
        f"Received signal {signum}, initiating graceful shutdown",
        extra={"stage": "SHUTDOWN", "current_job_id": current_job_id}
    )
    shutdown_requested = True


def worker_loop():
    """
    Main worker loop that continuously processes jobs.
    
    The loop:
    1. Polls database for PENDING jobs
    2. Processes jobs through all pipeline stages
    3. Sends email notifications on completion
    4. Handles errors gracefully
    5. Supports graceful shutdown on SIGTERM/SIGINT
    """
    global shutdown_requested
    
    # Register signal handlers for graceful shutdown
    signal.signal(signal.SIGTERM, signal_handler)
    signal.signal(signal.SIGINT, signal_handler)
    
    logger.info(
        "Worker service starting",
        extra={"stage": "STARTUP", "poll_interval": settings.worker_poll_interval}
    )
    
    consecutive_errors = 0
    max_consecutive_errors = 10
    
    while not shutdown_requested:
        db = SessionLocal()
        try:
            # Fetch pending job
            job = fetch_pending_job(db)
            
            if job:
                logger.info(
                    f"Processing job",
                    extra={"job_id": str(job.job_id), "stage": "FETCH"}
                )
                
                # Store job info before processing
                job_id = str(job.job_id)
                operator_email = job.operator_email
                
                # Process the job
                success = process_job(job, db)
                
                # Refresh job to get updated error message
                db.refresh(job)
                
                # Send email notification
                try:
                    # Prepare job details for email
                    job_details = {
                        'pipeline_version': job.pipeline_version,
                        'stage': job.stage,
                        'sample_count': len(samples) if 'samples' in locals() else None
                    }
                    
                    email_sent = send_job_completion_email(
                        operator_email=operator_email,
                        job_id=job_id,
                        status="SUCCEEDED" if success else "FAILED",
                        error=job.last_error if not success else None,
                        job_details=job_details
                    )
                    if not email_sent:
                        logger.warning(
                            f"Failed to send email notification",
                            extra={"job_id": job_id, "stage": "NOTIFICATION"}
                        )
                except Exception as e:
                    logger.error(
                        f"Error sending email notification: {e}",
                        extra={"job_id": job_id, "stage": "NOTIFICATION"},
                        exc_info=True
                    )
                
                # Reset error counter on successful job processing
                consecutive_errors = 0
            else:
                # No pending jobs, wait before checking again
                if consecutive_errors > 0:
                    consecutive_errors = 0  # Reset on successful poll
                time.sleep(settings.worker_poll_interval)
                
        except Exception as e:
            consecutive_errors += 1
            logger.error(
                f"Error in worker loop: {e}",
                extra={"stage": "ERROR", "consecutive_errors": consecutive_errors},
                exc_info=True
            )
            
            # If too many consecutive errors, wait longer before retrying
            if consecutive_errors >= max_consecutive_errors:
                logger.error(
                    f"Too many consecutive errors ({consecutive_errors}), "
                    f"waiting {settings.worker_poll_interval * 5} seconds before retry",
                    extra={"stage": "ERROR"}
                )
                time.sleep(settings.worker_poll_interval * 5)
            else:
                time.sleep(settings.worker_poll_interval)
        finally:
            db.close()
    
    logger.info(
        "Worker service shutting down gracefully",
        extra={"stage": "SHUTDOWN", "current_job_id": current_job_id}
    )


if __name__ == "__main__":
    try:
        worker_loop()
    except KeyboardInterrupt:
        logger.info("Worker service shutting down", extra={"stage": "SHUTDOWN"})
    except Exception as e:
        logger.critical(
            f"Fatal error in worker: {e}",
            extra={"stage": "FATAL"},
            exc_info=True
        )
        sys.exit(1)
