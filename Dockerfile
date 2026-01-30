FROM python:3.11-slim

WORKDIR /app

# Install dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application files
COPY phd_search.py .
COPY config.py .

# Create data directory for database and logs
RUN mkdir -p /app/data

# Set environment variable for data path
ENV DATA_PATH=/app/data

CMD ["python", "phd_search.py"]
