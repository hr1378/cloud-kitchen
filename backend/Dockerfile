FROM python:3.13-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .

RUN useradd --create-home --uid 10001 appuser \
    && mkdir -p /app/app/static/uploads \
    && chown -R appuser:appuser /app
USER appuser
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
EXPOSE 8000

# Production default. Override command for workers.
# Workers (separate processes, same image):
#   python -m app.workers.relay
#   python -m app.workers.consumer --name kitchen-stats
CMD ["gunicorn", "--bind=0.0.0.0:8000", "--worker-class=gthread", "--workers=2", "--threads=8", "--graceful-timeout=30", "--timeout=0", "--access-logfile=-", "--error-logfile=-", "wsgi:app"]
