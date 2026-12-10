FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
# one process per container so /metrics sees every request; scale with more containers
CMD ["gunicorn", "-w", "1", "--threads", "4", "-b", "0.0.0.0:8081", "insights.api:create_app()"]
