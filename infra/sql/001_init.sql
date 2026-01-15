-- Genomic Platform Database Schema
-- Initialization script for PostgreSQL

-- Create jobs table
CREATE TABLE IF NOT EXISTS jobs (
    job_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    operator_email TEXT NOT NULL,
    state TEXT NOT NULL DEFAULT 'PENDING',
    stage TEXT,
    progress INTEGER DEFAULT 0,
    params_json JSONB,
    pipeline_version TEXT,
    results_s3_prefix TEXT,
    last_error TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Create indexes on jobs table
CREATE INDEX IF NOT EXISTS idx_jobs_state ON jobs(state);
CREATE INDEX IF NOT EXISTS idx_jobs_updated_at ON jobs(updated_at);

-- Create samples table
CREATE TABLE IF NOT EXISTS samples (
    sample_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    job_id UUID NOT NULL REFERENCES jobs(job_id) ON DELETE CASCADE,
    sample_name TEXT NOT NULL,
    group_label TEXT NOT NULL,
    fastq_s3_key TEXT NOT NULL,
    qc_status TEXT DEFAULT 'PENDING',
    qc_attempts INTEGER DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Create indexes on samples table
CREATE INDEX IF NOT EXISTS idx_samples_job_id ON samples(job_id);
CREATE UNIQUE INDEX IF NOT EXISTS idx_samples_job_name_unique ON samples(job_id, sample_name);

-- Create function to update updated_at timestamp
CREATE OR REPLACE FUNCTION update_updated_at_column()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = CURRENT_TIMESTAMP;
    RETURN NEW;
END;
$$ language 'plpgsql';

-- Create trigger to automatically update updated_at
CREATE TRIGGER update_jobs_updated_at BEFORE UPDATE ON jobs
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

-- Add check constraints
ALTER TABLE jobs ADD CONSTRAINT chk_jobs_state 
    CHECK (state IN ('PENDING', 'RUNNING', 'SUCCEEDED', 'FAILED'));

ALTER TABLE samples ADD CONSTRAINT chk_samples_qc_status 
    CHECK (qc_status IN ('PENDING', 'PASSED', 'FAILED', 'RETRYING'));

ALTER TABLE samples ADD CONSTRAINT chk_samples_qc_attempts 
    CHECK (qc_attempts >= 0 AND qc_attempts <= 3);
