# Build with the crosspost/ folder as the build context:
#   gcloud builds submit crosspost --tag <image>
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
RUN pip install --no-cache-dir "httpx>=0.27.0"
WORKDIR /app
COPY . /app/crosspost
USER nobody
CMD ["python", "-m", "crosspost"]
