FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends default-jre-headless poppler-utils && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY backend/ backend/
COPY worker/tla2tools.jar worker/tla2tools.jar
RUN pip install --no-cache-dir ./backend
ENV PYTHONPATH=/app/backend/src TLC_JAR_PATH=/app/worker/tla2tools.jar
CMD ["uvicorn", "api.app:app", "--host", "0.0.0.0", "--port", "8000"]
