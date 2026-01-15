# Genomic Analytics Platform

A production-ready backend platform for genomic data analysis, built with FastAPI and containerized for AWS deployment.

## Architecture

### Components

1. **Control Plane API** (`apps/control-plane/`)
   - FastAPI REST API for job management
   - Handles job creation, status queries, and result presigned URLs
   - Manages presigned PUT URLs for FASTQ uploads
   - PostgreSQL database for job metadata

2. **Worker Service** (`apps/worker/`)
   - Background service that processes genomic analysis jobs
   - Executes bioinformatics pipeline stages: QC → MAPPING → COUNTING → DE → PACKAGE
   - Downloads FASTQ files from S3, runs pipeline, uploads results
   - Sends email notifications via AWS SES

3. **Database** (PostgreSQL RDS)
   - `jobs` table: Job metadata, state, progress, parameters
   - `samples` table: Sample information per job

4. **Storage** (AWS S3)
   - FASTQ input files (1-6GB per sample)
   - Final analysis artifacts
   - Temporary BAM files (deleted after counting)

### Data Flow

```
1. Client → POST /v1/jobs → Control Plane
   ↓
2. Control Plane creates DB records, returns presigned PUT URLs
   ↓
3. Client uploads FASTQ files directly to S3
   ↓
4. Worker fetches PENDING job from DB
   ↓
5. Worker downloads FASTQ from S3 to /work/{job_id}
   ↓
6. Worker executes pipeline stages:
   - QC (with max 3 retries per sample)
   - MAPPING (generates BAM)
   - COUNTING (reads BAM, then deletes it)
   - DE (differential expression)
   - PACKAGE (creates final artifacts)
   ↓
7. Worker uploads final outputs to S3
   ↓
8. Worker updates job state → SUCCEEDED/FAILED
   ↓
9. Worker sends email notification via SES
   ↓
10. Client → GET /v1/jobs/{job_id}/results/presign → Control Plane
    ↓
11. Control Plane returns presigned GET URLs for download
```

### Resource Model

#### Disk Usage (per job)
- **Input**: FASTQ files (1-6GB per sample, typically 2-4 samples per job)
- **Temporary**: BAM files (1-3GB per sample, deleted after counting)
- **Output**: Final artifacts (~500MB-2GB per job)
- **Workspace**: `/work/{job_id}` cleaned up after completion

#### Storage Strategy
- **Local EBS (`/work`)**: Temporary workspace during processing
- **S3**: Permanent storage for inputs and final outputs
- **BAM files**: Generated locally, used for counting, then deleted (not stored in S3)

### Deployment Pipeline

1. **CI/CD** (GitHub Actions)
   - Builds Docker images for control-plane and worker
   - Pushes to AWS ECR
   - Deploys to pre-prod EC2 instance
   - Runs health checks (`/readyz`)
   - Promotes same image to prod EC2
   - Automatic rollback if prod healthcheck fails

2. **Deployment Scripts** (`deploy/`)
   - `deploy.sh`: Deploys new image to EC2
   - `rollback.sh`: Rolls back to previous image

3. **Infrastructure**
   - EC2 instances (pre-prod and prod)
   - RDS PostgreSQL database
   - S3 buckets for storage
   - CloudWatch Logs for monitoring
   - AWS SES for email notifications

### Failure Handling

#### Job Failures
- Worker catches pipeline errors and updates job state to `FAILED`
- Error message stored in `jobs.last_error`
- Email notification sent to operator
- Workspace cleaned up even on failure

#### QC Retries
- Maximum 3 QC attempts per sample
- Tracked in `samples.qc_attempts`
- Sample marked as failed if all retries exhausted

#### Service Failures
- Health checks (`/healthz`, `/readyz`) monitor service availability
- CloudWatch Logs capture all JSON-structured logs
- Automatic rollback on prod healthcheck failure

### Resume Alignment

Jobs can be resumed if worker crashes:
- Worker checks `state = 'RUNNING'` jobs on startup
- If job is RUNNING but worker restarted, job can be reset to PENDING
- Alternatively, implement checkpointing in pipeline stages

## Development

### Prerequisites
- Python 3.11
- Docker and Docker Compose
- PostgreSQL (or use docker-compose for local dev)
- AWS credentials configured (for S3/SES)

### Local Setup

1. Copy `.env.example` to `.env` and configure:
   ```bash
   cp .env.example .env
   ```

2. Start services:
   ```bash
   docker-compose up -d
   ```

3. Initialize database:
   ```bash
   docker-compose exec control-plane python -m app.db init
   ```

4. Access API:
   - Control Plane: http://localhost:8000
   - API Docs: http://localhost:8000/docs

### Environment Variables

See `.env.example` for required configuration:
- Database connection (PostgreSQL)
- AWS credentials (S3, SES)
- S3 bucket names
- Email configuration

## Monitoring

All services log JSON-structured logs to stdout:
- `job_id`: Associated job identifier
- `stage`: Current pipeline stage
- `latency_ms`: Request/operation latency

CloudWatch agent on EC2 collects these logs automatically.

## API Endpoints

### POST /v1/jobs
Create a new analysis job and get presigned URLs for FASTQ upload.

### GET /v1/jobs/{job_id}
Get job status, stage, progress, and errors.

### GET /v1/jobs/{job_id}/results/presign
Get presigned GET URLs for downloading final results.

### GET /healthz
Basic health check.

### GET /readyz
Health check with database connectivity verification.
