FROM python:3.13-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .

# API server (run via: python run.py or gunicorn wsgi:app)
# Workers (separate processes, same image):
#   python -m app.workers.relay
#   python -m app.workers.consumer --name kitchen-stats
CMD ["python", "run.py"]
