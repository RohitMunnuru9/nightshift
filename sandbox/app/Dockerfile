FROM python:3.12-slim
WORKDIR /app
RUN pip install --no-cache-dir \
      "fastapi==0.115.*" "uvicorn==0.32.*" "httpx==0.27.*" \
      "psycopg[binary]==3.2.*" "psycopg-pool==3.2.*"
COPY . /app
ENV PYTHONUNBUFFERED=1
