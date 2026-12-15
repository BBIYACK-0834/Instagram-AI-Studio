FROM python:3.12-slim-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg fonts-noto-cjk && rm -rf /var/lib/apt/lists/*
WORKDIR /app
ENV PLAYWRIGHT_BROWSERS_PATH=/ms-playwright
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt \
    && playwright install --with-deps chromium \
    && chmod -R a+rX /ms-playwright
COPY main.py work_mcp.py content_guardrails.py carousel_renderer.py reel_renderer.py cheongchun_serial.py upcoming_queue.py link_hub.py gpt_actions.py work_publish.html ./
COPY assets ./assets
RUN mkdir -p /var/lib/studio-media && chown 10001:10001 /var/lib/studio-media
ENV STUDIO_MEDIA_ROOT=/var/lib/studio-media
USER 10001:10001
EXPOSE 8000
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
