FROM python:3.12-slim
WORKDIR /app
COPY . .
RUN pip install --no-cache-dir -r requirements.txt
CMD uvicorn app:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1
