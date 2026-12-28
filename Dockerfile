FROM python:3.13-slim

# Settings, password and caches live in /data. Set TZ to your time zone.
ENV ANTENARR_STATE=/data \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

RUN useradd --system --uid 10001 --no-create-home --shell /usr/sbin/nologin antenarr \
    && install -d -o antenarr -g antenarr -m 700 /data

WORKDIR /app
COPY antenarr/ antenarr/
# readable by the app user, also when the checkout was made with a strict umask
RUN chmod -R a+rX antenarr

USER antenarr
VOLUME /data
EXPOSE 8484

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python3 -c "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:%s/health' % os.environ.get('ANTENARR_PORT', '8484'), timeout=4)"

CMD ["python3", "-m", "antenarr"]
