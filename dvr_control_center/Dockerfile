FROM python:3.12-slim-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg procps tzdata && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY dcc.py dcc_layout.py dcc_pages.py dcc_ui.py dcc_config_read.py dcc_time.py dcc_config.html dcc_archive.py dcc_archive.html dcc_stream.py dcc_playback_probe.py dcc_file_query_probe_v7.py dcc_recordings.py dcc_quality.py dcc_history.py /app/
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
EXPOSE 8080
CMD ["python3", "/app/dcc.py", "--ha-options", "/data/options.json"]
