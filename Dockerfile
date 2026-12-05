FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg ca-certificates curl unzip && rm -rf /var/lib/apt/lists/*
# YouTube extraction requires a JavaScript runtime for full format availability.
RUN curl -fsSL https://deno.land/install.sh | sh
ENV PATH="/root/.deno/bin:${PATH}"
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && python -c "import fastapi, starlette; print('FastAPI', fastapi.__version__, 'Starlette', starlette.__version__); assert fastapi.__version__ == '0.110.3' and starlette.__version__ == '0.37.2'"
COPY . .
RUN mkdir -p /app/data /app/data/downloads
EXPOSE 8000
CMD ["sh", "-c", "uvicorn main:app --host 0.0.0.0 --port ${PORT:-8000}"]
