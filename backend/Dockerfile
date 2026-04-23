FROM python:3.12-slim

# curl is used by the entrypoint to health-check Ollama and pull models
RUN apt-get update \
    && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install Python dependencies first — separate layer for better cache reuse
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application code
COPY app/ ./app/

# Copy and enable the startup script
COPY entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh

# Ensure runtime directories exist inside the image
RUN mkdir -p data/uploads data/chromadb logs

EXPOSE 8000

ENTRYPOINT ["/entrypoint.sh"]
