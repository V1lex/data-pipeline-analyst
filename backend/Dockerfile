FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends poppler-utils && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY backend/ backend/
RUN pip install --no-cache-dir ./backend
ENV PYTHONPATH=/app/backend/src
CMD ["uvicorn", "api.app:app", "--host", "0.0.0.0", "--port", "8000"]
