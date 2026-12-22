FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
RUN useradd -m bot && mkdir -p /state && chown -R bot /state /app/data
USER bot
ENV NO_VENV=1 STATE_DIR=/state PYTHONUNBUFFERED=1
VOLUME /state
CMD ["python", "run.py"]
