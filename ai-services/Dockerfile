# ============================================================================
# MBG Smart Logistics — AI Service Dockerfile (NVIDIA GPU)
# ============================================================================
# Base: NVIDIA CUDA 12.8 + Ubuntu 22.04
# Target: RTX 5050 (sm_120 / Blackwell), 8GB VRAM, 16GB RAM
# NOTE: RTX 5050 requires PyTorch built for CUDA 12.8+ (sm_120 support)
# ============================================================================

FROM nvidia/cuda:12.8.1-devel-ubuntu22.04

# Prevent interactive prompts during package installation
ENV DEBIAN_FRONTEND=noninteractive
ENV TZ=Asia/Jakarta

# Install Python 3.11 and system dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    python3.11 \
    python3.11-dev \
    python3-pip \
    libgl1-mesa-glx \
    libglib2.0-0 \
    libsm6 \
    libxext6 \
    libxrender1 \
    libgomp1 \
    wget \
    && rm -rf /var/lib/apt/lists/*

# Set Python 3.11 as default
RUN update-alternatives --install /usr/bin/python3 python3 /usr/bin/python3.11 1 \
    && update-alternatives --install /usr/bin/python python /usr/bin/python3.11 1

# Upgrade pip
RUN python3 -m pip install --upgrade pip setuptools wheel

WORKDIR /app

# Copy and install all requirements
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application code
COPY app.py .

# Expose FastAPI port
EXPOSE 9000

# Health check
HEALTHCHECK --interval=30s --timeout=10s --start-period=60s --retries=3 \
    CMD python3 -c "import httpx; r = httpx.get('http://localhost:9000/health'); assert r.status_code == 200"

# Run with uvicorn
CMD ["python3", "-m", "uvicorn", "app:app", "--host", "0.0.0.0", "--port", "9000", "--workers", "1"]
