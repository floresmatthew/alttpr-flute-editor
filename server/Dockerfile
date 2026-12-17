# Flute tune library. Build for AWS Graviton (t4g) with:
#   docker buildx build --platform linux/arm64 -t flute-library .
# Official Docker image, mirrored on AWS Public ECR (avoids Docker Hub pull limits)
FROM public.ecr.aws/docker/library/python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY app.py ./
COPY data ./data
COPY services ./services
COPY web ./web
COPY static ./static

RUN useradd --system --uid 10001 --no-create-home app
USER app

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=4).status == 200 else 1)"

CMD ["gunicorn", "--workers", "2", "--no-control-socket", "--bind", "0.0.0.0:8000", "--access-logfile", "-", "app:create_app()"]
