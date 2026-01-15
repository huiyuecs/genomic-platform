#!/bin/bash
# Rollback script for genomic-platform
# Usage: ./rollback.sh [preprod|prod]
#
# This script:
# 1. Reads the previous image tag from a stored file
# 2. Stops existing containers
# 3. Starts containers with the previous image
# 4. Performs health checks

set -euo pipefail

ENVIRONMENT=${1:-preprod}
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

log_info "Rolling back $ENVIRONMENT environment"

# Check if docker-compose file exists
COMPOSE_FILE="docker-compose.$ENVIRONMENT.yml"
if [ ! -f "$COMPOSE_FILE" ]; then
    log_error "Docker compose file not found: $COMPOSE_FILE"
    exit 1
fi

# Get the previous image tag from a stored file
PREVIOUS_TAG_FILE="/opt/genomic-platform/.previous_image_tag"
if [ -f "$PREVIOUS_TAG_FILE" ]; then
    PREVIOUS_TAG=$(cat "$PREVIOUS_TAG_FILE")
    log_info "Rolling back to previous image tag: $PREVIOUS_TAG"
else
    log_warn "No previous image tag found, attempting to use 'latest' tag"
    PREVIOUS_TAG="latest"
fi

# Verify the previous image exists
log_info "Verifying previous image exists..."
if ! docker image inspect "$ECR_REGISTRY/$ECR_REPOSITORY/control-plane:$PREVIOUS_TAG" > /dev/null 2>&1; then
    log_warn "Previous image not found locally, attempting to pull..."
    
    # Login to ECR
    if ! aws ecr get-login-password --region "$AWS_REGION" | docker login --username AWS --password-stdin "$ECR_REGISTRY"; then
        log_error "Failed to login to ECR"
        exit 1
    fi
    
    # Pull previous images
    if ! docker pull "$ECR_REGISTRY/$ECR_REPOSITORY/control-plane:$PREVIOUS_TAG"; then
        log_error "Failed to pull previous control-plane image"
        exit 1
    fi
    
    if ! docker pull "$ECR_REGISTRY/$ECR_REPOSITORY/worker:$PREVIOUS_TAG"; then
        log_error "Failed to pull previous worker image"
        exit 1
    fi
fi

# Stop existing containers
log_info "Stopping existing containers..."
docker-compose -f "$COMPOSE_FILE" down || true

# Update environment variables for docker-compose
export IMAGE_TAG=$PREVIOUS_TAG
export ECR_REGISTRY=$ECR_REGISTRY
export ECR_REPOSITORY=$ECR_REPOSITORY

# Start containers with previous image
log_info "Starting containers with previous image ($PREVIOUS_TAG)..."
if ! docker-compose -f "$COMPOSE_FILE" up -d; then
    log_error "Failed to start containers with previous image"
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
            log_info "Rollback successful!"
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

log_error "Rollback health check failed after $MAX_RETRIES attempts"
log_error "Checking container logs..."
docker-compose -f "$COMPOSE_FILE" logs --tail=50
exit 1
