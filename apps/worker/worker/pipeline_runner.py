"""Bioinformatics pipeline execution."""
import subprocess
import shutil
from pathlib import Path
from typing import List, Dict, Tuple
import logging
from worker.config import settings

logger = logging.getLogger(__name__)

# Maximum QC retries per sample
MAX_QC_RETRIES = 3


def run_command(cmd: List[str], cwd: Path = None, stage: str = None, job_id: str = None) -> Tuple[bool, str]:
    """
    Run a shell command and return success status and output.
    
    Args:
        cmd: Command to run as list of strings
        cwd: Working directory
        stage: Pipeline stage name for logging
        job_id: Job ID for logging
    
    Returns:
        Tuple of (success: bool, output: str)
    """
    try:
        logger.info(f"Running command: {' '.join(cmd)}", extra={"job_id": job_id, "stage": stage})
        result = subprocess.run(
            cmd,
            cwd=cwd,
            capture_output=True,
            text=True,
            check=False
        )
        
        if result.returncode == 0:
            logger.info(f"Command succeeded", extra={"job_id": job_id, "stage": stage})
            return True, result.stdout
        else:
            logger.error(
                f"Command failed: {result.stderr}",
                extra={"job_id": job_id, "stage": stage}
            )
            return False, result.stderr
            
    except Exception as e:
        logger.error(f"Error running command: {e}", extra={"job_id": job_id, "stage": stage}, exc_info=True)
        return False, str(e)


def run_qc(fastq_path: Path, output_dir: Path, job_id: str, sample_name: str) -> bool:
    """
    Run Quality Control (QC) stage.
    
    Mock implementation: Creates a QC report file.
    In production, this would run FastQC or similar tool.
    
    Args:
        fastq_path: Path to FASTQ file
        output_dir: Output directory for QC results
        job_id: Job ID
        sample_name: Sample name
    
    Returns:
        True if QC passed, False otherwise
    """
    stage = "QC"
    logger.info(f"Running QC for {sample_name}", extra={"job_id": job_id, "stage": stage})
    
    output_dir.mkdir(parents=True, exist_ok=True)
    qc_report = output_dir / f"{sample_name}_qc_report.txt"
    
    # Mock QC: Check if FASTQ file exists and has reasonable size
    if not fastq_path.exists():
        logger.error(f"FASTQ file not found: {fastq_path}", extra={"job_id": job_id, "stage": stage})
        return False
    
    file_size_mb = fastq_path.stat().st_size / (1024 * 1024)
    if file_size_mb < 100:  # Mock check: file too small
        logger.warning(f"FASTQ file too small: {file_size_mb}MB", extra={"job_id": job_id, "stage": stage})
        with open(qc_report, 'w') as f:
            f.write(f"QC FAILED: File size {file_size_mb}MB is below threshold\n")
        return False
    
    # Mock successful QC
    with open(qc_report, 'w') as f:
        f.write(f"QC PASSED\n")
        f.write(f"Sample: {sample_name}\n")
        f.write(f"File size: {file_size_mb:.2f}MB\n")
        f.write(f"Reads: Mock read count\n")
    
    logger.info(f"QC passed for {sample_name}", extra={"job_id": job_id, "stage": stage})
    return True


def run_mapping(fastq_path: Path, reference_path: Path, output_dir: Path, job_id: str, sample_name: str) -> Path:
    """
    Run Mapping stage (align reads to reference).
    
    Mock implementation: Creates a BAM file placeholder.
    In production, this would run STAR, HISAT2, or similar aligner.
    
    Args:
        fastq_path: Path to FASTQ file
        reference_path: Path to reference genome
        output_dir: Output directory
        job_id: Job ID
        sample_name: Sample name
    
    Returns:
        Path to generated BAM file
    """
    stage = "MAPPING"
    logger.info(f"Running mapping for {sample_name}", extra={"job_id": job_id, "stage": stage})
    
    output_dir.mkdir(parents=True, exist_ok=True)
    bam_path = output_dir / f"{sample_name}.bam"
    
    # Mock mapping: Create a placeholder BAM file
    # In production: subprocess.run(['star', '--runMode', 'alignReads', ...])
    with open(bam_path, 'wb') as f:
        # Write a small placeholder (in production this would be a real BAM file)
        f.write(b"BAM placeholder\n")
    
    logger.info(f"Mapping completed for {sample_name}", extra={"job_id": job_id, "stage": stage})
    return bam_path


def run_counting(bam_path: Path, output_dir: Path, job_id: str, sample_name: str) -> Path:
    """
    Run Counting stage (count reads per gene).
    
    Mock implementation: Creates a count file.
    In production, this would run featureCounts, HTSeq, or similar.
    
    Args:
        bam_path: Path to BAM file
        output_dir: Output directory
        job_id: Job ID
        sample_name: Sample name
    
    Returns:
        Path to count file
    """
    stage = "COUNTING"
    logger.info(f"Running counting for {sample_name}", extra={"job_id": job_id, "stage": stage})
    
    output_dir.mkdir(parents=True, exist_ok=True)
    count_path = output_dir / f"{sample_name}_counts.txt"
    
    # Mock counting: Create a count file
    # In production: subprocess.run(['featureCounts', '-a', 'annotation.gtf', ...])
    with open(count_path, 'w') as f:
        f.write("GeneID\tCount\n")
        f.write("GENE1\t1000\n")
        f.write("GENE2\t2000\n")
        f.write("GENE3\t1500\n")
    
    logger.info(f"Counting completed for {sample_name}", extra={"job_id": job_id, "stage": stage})
    return count_path


def run_differential_expression(count_files: List[Path], output_dir: Path, job_id: str, groups: Dict[str, str]) -> Path:
    """
    Run Differential Expression (DE) analysis.
    
    Mock implementation: Creates a DE results file.
    In production, this would run DESeq2, edgeR, or similar.
    
    Args:
        count_files: List of count file paths
        output_dir: Output directory
        job_id: Job ID
        groups: Dictionary mapping sample names to group labels
    
    Returns:
        Path to DE results file
    """
    stage = "DE"
    logger.info(f"Running differential expression analysis", extra={"job_id": job_id, "stage": stage})
    
    output_dir.mkdir(parents=True, exist_ok=True)
    de_results = output_dir / "de_results.txt"
    
    # Mock DE analysis: Create results file
    # In production: R script with DESeq2
    with open(de_results, 'w') as f:
        f.write("GeneID\tlog2FoldChange\tpvalue\tpadj\n")
        f.write("GENE1\t1.5\t0.001\t0.01\n")
        f.write("GENE2\t-0.8\t0.05\t0.1\n")
        f.write("GENE3\t2.1\t0.0001\t0.001\n")
    
    logger.info(f"DE analysis completed", extra={"job_id": job_id, "stage": stage})
    return de_results


def run_package(results_dir: Path, output_dir: Path, job_id: str) -> Path:
    """
    Package final results into a tarball.
    
    Args:
        results_dir: Directory containing all results
        output_dir: Output directory for package
        job_id: Job ID
    
    Returns:
        Path to packaged results tarball
    """
    stage = "PACKAGE"
    logger.info(f"Packaging results", extra={"job_id": job_id, "stage": stage})
    
    output_dir.mkdir(parents=True, exist_ok=True)
    package_path = output_dir / f"{job_id}_results.tar.gz"
    
    # Create tarball
    shutil.make_archive(
        str(package_path.with_suffix('')),
        'gztar',
        results_dir
    )
    
    logger.info(f"Results packaged: {package_path}", extra={"job_id": job_id, "stage": stage})
    return package_path


def cleanup_bam_files(workspace: Path, job_id: str) -> None:
    """
    Delete all BAM files from workspace after counting is complete.
    
    Args:
        workspace: Workspace directory
        job_id: Job ID
    """
    logger.info(f"Cleaning up BAM files", extra={"job_id": job_id, "stage": "CLEANUP"})
    
    bam_files = list(workspace.rglob("*.bam"))
    for bam_file in bam_files:
        try:
            bam_file.unlink()
            logger.info(f"Deleted BAM file: {bam_file}", extra={"job_id": job_id})
        except Exception as e:
            logger.warning(f"Failed to delete BAM file {bam_file}: {e}", extra={"job_id": job_id})
