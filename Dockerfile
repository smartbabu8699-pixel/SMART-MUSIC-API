FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg ca-certificates && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir --force-reinstall -r requirements.txt && python -c "import fastapi; print('INSTALLED FASTAPI:', fastapi.__version__); assert fastapi.__version__ == '0.115.12', 'Wrong FastAPI version installed'"
COPY . .
RUN mkdir -p /app/data /app/data/downloads
EXPOSE 8000
CMD ["sh", "-c", "uvicorn main:app --host 0.0.0.0 --port ${PORT:-8000}"]
