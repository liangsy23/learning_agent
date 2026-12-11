FROM python:3.12-slim
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-chi-sim tesseract-ocr-eng && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN --mount=type=secret,id=build_ca \
    if [ -f /run/secrets/build_ca ]; then export PIP_CERT=/run/secrets/build_ca; fi; \
    pip install --no-cache-dir -r requirements.txt
COPY --chown=10001:10001 learning learning
COPY --chown=10001:10001 migrations migrations
COPY --chown=10001:10001 alembic.ini .
RUN useradd --system --uid 10001 app && mkdir /files && chown app /files
USER app
CMD ["sh","-ec","alembic upgrade head && exec uvicorn learning.main:app --host 0.0.0.0 --port 8010 --no-access-log"]
