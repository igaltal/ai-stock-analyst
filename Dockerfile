FROM python:3.11-slim

WORKDIR /app

# Install dependencies first (cached layer)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy source
COPY . .

EXPOSE 5001 8501

# Default: run Flask API. Override CMD in docker-compose for Streamlit.
CMD ["python", "run.py"]
