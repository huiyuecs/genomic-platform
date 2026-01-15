#!/bin/bash
# Deployment script for genomic-platform
# Usage: ./deploy.sh [preprod|prod]
#
# This script:
# 1. Logs into AWS ECR
# 2. Pulls the specified Docker images
# 3. Stops existing containers
# 4. Starts new containers with the new images
# 5. Performs health checks
# 6. Saves the image tag for potential rollback

set -euo pipefail

ENVIRONMENT=${1:-preprod}
IMAGE_TAG=${IMAGE_TAG:-latest}
ECR_REGISTRY=${ECR_REGISTRY:-123456789012.dkr.ecr.us-east-1.amazonaws.com}
ECR_REPOSITORY=${ECR_REPOSITORY:-genomic-platform}
AWS_REGION=${AWS_REGION:-us-east-1}

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

log_info() {
    echo -e "${GREEN}[INFO]${NC} $1"
}

log_warn() {
    echo -e "${YELLOW}[WARN]${NC} $1"
}

log_error() {
    echo -e "${RED}[ERROR]${NC} $1"
}

# Validate environment
if [[ ! "$ENVIRONMENT" =~ ^(preprod|prod)$ ]]; then
    log_error "Invalid environment: $ENVIRONMENT. Must be 'preprod' or 'prod'"
    exit 1
fi

log_info "Deploying to $ENVIRONMENT environment with image tag: $IMAGE_TAG"

# Check if docker-compose file exists
COMPOSE_FILE="docker-compose.$ENVIRONMENT.yml"
if [ ! -f "$COMPOSE_FILE" ]; then
    log_error "Docker compose file not found: $COMPOSE_FILE"
    exit 1
fi

# Login to ECR
log_info "Logging into AWS ECR..."
if ! aws ecr get-login-password --region "$AWS_REGION" | docker login --username AWS --password-stdin "$ECR_REGISTRY"; then
    log_error "Failed to login to ECR"
    exit 1
fi

# Save current image tag for rollback (if deploying to prod)
if [ "$ENVIRONMENT" == "prod" ]; then
    PREVIOUS_TAG_FILE="/opt/genomic-platform/.previous_image_tag"
    if [ -f "$COMPOSE_FILE" ]; then
        CURRENT_TAG=$(grep -oP 'image:\s*\S+:\K\S+' "$COMPOSE_FILE" | head -1 || echo "latest")
        echo "$CURRENT_TAG" > "$PREVIOUS_TAG_FILE"
        log_info "Saved current image tag for rollback: $CURRENT_TAG"
    fi
fi

# Pull Docker images
log_info "Pulling Docker images..."
if ! docker pull "$ECR_REGISTRY/$ECR_REPOSITORY/control-plane:$IMAGE_TAG"; then
    log_error "Failed to pull control-plane image"
    exit 1
fi

if ! docker pull "$ECR_REGISTRY/$ECR_REPOSITORY/worker:$IMAGE_TAG"; then
    log_error "Failed to pull worker image"
    exit 1
fi

log_info "Successfully pulled both images"

# Tag images as latest for convenience
docker tag "$ECR_REGISTRY/$ECR_REPOSITORY/control-plane:$IMAGE_TAG" \
           "$ECR_REGISTRY/$ECR_REPOSITORY/control-plane:latest" || true
docker tag "$ECR_REGISTRY/$ECR_REPOSITORY/worker:$IMAGE_TAG" \
           "$ECR_REGISTRY/$ECR_REPOSITORY/worker:latest" || true

# Stop existing containers
log_info "Stopping existing containers..."
docker-compose -f "$COMPOSE_FILE" down || true

# Update environment variables for docker-compose
export IMAGE_TAG=$IMAGE_TAG
export ECR_REGISTRY=$ECR_REGISTRY
export ECR_REPOSITORY=$ECR_REPOSITORY

# Start new containers
log_info "Starting new containers..."
if ! docker-compose -f "$COMPOSE_FILE" up -d; then
    log_error "Failed to start containers"
    exit 1
fi

# Wait for services to be healthy
log_info "Waiting for services to be healthy..."
sleep 10

# Health check with retries
log_info "Performing health check..."
MAX_RETRIES=30
RETRY_INTERVAL=2
HEALTH_CHECK_URL="http://localhost:8000/readyz"

for i in $(seq 1 $MAX_RETRIES); do
    if curl -f -s "$HEALTH_CHECK_URL" > /dev/null 2>&1; then
        log_info "Health check passed!"
        
        # Verify both services are running
        if docker-compose -f "$COMPOSE_FILE" ps | grep -q "Up"; then
            log_info "All services are running"
            log_info "Deployment successful!"
            exit 0
        else
            log_warn "Health check passed but some services may not be running"
        fi
    fi
    
    if [ $i -lt $MAX_RETRIES ]; then
        log_warn "Health check attempt $i/$MAX_RETRIES failed, retrying in ${RETRY_INTERVAL}s..."
        sleep $RETRY_INTERVAL
    fi
done

log_error "Health check failed after $MAX_RETRIES attempts"
log_error "Checking container logs..."
docker-compose -f "$COMPOSE_FILE" logs --tail=50
exit 1
