# The web version for the team, on Render. Steps: devtools/webchat/RENDER.md
FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends \
      libgl1 libegl1 libglib2.0-0 libdbus-1-3 libfontconfig1 libfreetype6 libxkbcommon0 fonts-dejavu-core fonts-noto-core \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY devtools/webchat/requirements-web.txt /tmp/requirements-web.txt
RUN pip install --no-cache-dir -r /tmp/requirements-web.txt
COPY . .
RUN test -f prism_terminal/core/ai_client.py || (echo "The engine folder prism_terminal is empty: its submodule was not fetched" && exit 1)
ENV PYTHONUNBUFFERED=1 PRISM_CHAT_HOME=/data
CMD ["python", "devtools/webchat/front.py", "--no-browser"]
