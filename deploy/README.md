# Deployment Scripts

This directory contains deployment scripts and docker-compose configurations for deploying the genomic-platform to EC2 instances.

## Files

- `deploy.sh` - Main deployment script
- `rollback.sh` - Rollback script for failed deployments
- `docker-compose.preprod.yml` - Docker Compose configuration for pre-production
- `docker-compose.prod.yml` - Docker Compose configuration for production

## Prerequisites

### On EC2 Instance

1. **Install Docker and Docker Compose**
   ```bash
   sudo yum install -y docker
   sudo systemctl start docker
   sudo systemctl enable docker
   sudo usermod -aG docker ec2-user
   
   # Install Docker Compose
   sudo curl -L "https://github.com/docker/compose/releases/latest/download/docker-compose-$(uname -s)-$(uname -m)" -o /usr/local/bin/docker-compose
   sudo chmod +x /usr/local/bin/docker-compose
   ```

2. **Install AWS CLI**
   ```bash
   curl "https://awscli.amazonaws.com/awscli-exe-linux-x86_64.zip" -o "awscliv2.zip"
   unzip awscliv2.zip
   sudo ./aws/install
   ```

3. **Install curl** (for health checks)
   ```bash
   sudo yum install -y curl
   ```

4. **Create workspace directory**
   ```bash
   sudo mkdir -p /mnt/workspace
   sudo chown ec2-user:ec2-user /mnt/workspace
   ```

5. **Setup project directory**
   ```bash
   sudo mkdir -p /opt/genomic-platform
   sudo chown ec2-user:ec2-user /opt/genomic-platform
   cd /opt/genomic-platform
   # Copy deploy scripts and docker-compose files here
   ```

6. **Configure environment variables**
   Create a `.env` file in `/opt/genomic-platform` with all required environment variables.

### AWS Setup

1. **ECR Repository**
   - Create ECR repositories: `genomic-platform/control-plane` and `genomic-platform/worker`
   - Ensure IAM user/role has permissions to push/pull images

2. **IAM Permissions**
   The EC2 instance role or IAM user needs:
   - `ecr:GetAuthorizationToken`
   - `ecr:BatchCheckLayerAvailability`
   - `ecr:GetDownloadUrlForLayer`
   - `ecr:BatchGetImage`

3. **Security Groups**
   - Allow inbound traffic on port 8000 (for API)
   - Allow outbound traffic for ECR, S3, SES, RDS

## Usage

### Manual Deployment

```bash
# Deploy to pre-production
cd /opt/genomic-platform
export IMAGE_TAG=abc123def456
export ECR_REGISTRY=123456789012.dkr.ecr.us-east-1.amazonaws.com
export ECR_REPOSITORY=genomic-platform
./deploy/deploy.sh preprod

# Deploy to production
./deploy/deploy.sh prod
```

### Rollback

```bash
# Rollback pre-production
./deploy/rollback.sh preprod

# Rollback production
./deploy/rollback.sh prod
```

## GitHub Actions CI/CD

The CI/CD pipeline automatically:
1. Builds Docker images on push to `main` or `develop`
2. Pushes images to ECR
3. Deploys to pre-prod (on `develop` branch)
4. Deploys to prod (on `main` branch)
5. Performs health checks
6. Rolls back on failure (prod only)

### Required GitHub Secrets

- `AWS_ACCESS_KEY_ID` - AWS access key
- `AWS_SECRET_ACCESS_KEY` - AWS secret key
- `ECR_REGISTRY` - ECR registry URL (e.g., `123456789012.dkr.ecr.us-east-1.amazonaws.com`)
- `EC2_PREPROD_HOST` - Pre-production EC2 hostname/IP
- `EC2_PROD_HOST` - Production EC2 hostname/IP
- `EC2_USER` - EC2 user (usually `ec2-user`)
- `EC2_SSH_KEY` - Private SSH key for EC2 access

## Health Checks

The deployment script performs health checks by calling:
```
GET http://localhost:8000/readyz
```

This endpoint checks:
- Service is running
- Database connectivity
- Returns 200 if healthy, 503 if not

## Rollback Mechanism

The deployment script automatically saves the current image tag before deploying to production. If deployment fails, the rollback script:
1. Reads the previous image tag from `.previous_image_tag`
2. Stops current containers
3. Starts containers with the previous image
4. Performs health checks

## Troubleshooting

### Deployment fails at health check

1. Check container logs:
   ```bash
   docker-compose -f docker-compose.prod.yml logs
   ```

2. Check if containers are running:
   ```bash
   docker-compose -f docker-compose.prod.yml ps
   ```

3. Manually test health endpoint:
   ```bash
   curl http://localhost:8000/readyz
   ```

### Cannot pull images from ECR

1. Verify AWS credentials:
   ```bash
   aws sts get-caller-identity
   ```

2. Test ECR login:
   ```bash
   aws ecr get-login-password --region us-east-1 | docker login --username AWS --password-stdin $ECR_REGISTRY
   ```

3. Verify image exists:
   ```bash
   aws ecr describe-images --repository-name genomic-platform/control-plane
   ```

### SSH connection issues

1. Verify SSH key permissions:
   ```bash
   chmod 600 ~/.ssh/deploy_key
   ```

2. Test SSH connection:
   ```bash
   ssh -i ~/.ssh/deploy_key ec2-user@$EC2_HOST
   ```

## Environment-Specific Configuration

### Pre-Production
- Restart policy: `unless-stopped`
- Log retention: 3 files, 10MB each
- Used for testing before production deployment

### Production
- Restart policy: `always`
- Log retention: 5 files, 10MB each
- Automatic rollback on deployment failure
- Health checks with longer timeouts
