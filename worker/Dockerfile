FROM python:3.11-slim

WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends libglib2.0-0 libgl1 && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir fastapi uvicorn paddleocr opencv-python-headless numpy pillow

COPY engines/ ./engines/
COPY worker/ ./worker/

EXPOSE 8080
CMD ["python3", "-c", "print('Mount FastAPI route calling worker.figure_worker.process_image_bytes')"]
