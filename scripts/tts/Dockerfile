FROM python:3.11-slim
ENV HF_HOME=/models PIP_NO_CACHE_DIR=1 PYTHONUNBUFFERED=1
RUN pip install torch==2.6.0 torchaudio==2.6.0 --index-url https://download.pytorch.org/whl/cpu
RUN pip install chatterbox-tts
WORKDIR /app
COPY server.py .
CMD ["python", "server.py"]
