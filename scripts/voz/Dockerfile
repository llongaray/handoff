FROM python:3.11-slim
ENV PIP_NO_CACHE_DIR=1 PYTHONUNBUFFERED=1
RUN pip install piper-tts==1.3.0
WORKDIR /voices
RUN python -m piper.download_voices pt_BR-faber-medium
WORKDIR /app
COPY server.py .
CMD ["python", "server.py"]
