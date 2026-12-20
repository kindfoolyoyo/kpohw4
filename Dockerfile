FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY api.py database.py worker.py ./
COPY orders/ orders/
COPY payments/ payments/
CMD ["sh", "-c", "exec gunicorn --bind 0.0.0.0:8000 --threads 4 ${SERVICE}.app:app"]
