FROM python:3.12-slim AS base
COPY --from=tailscale/tailscale:latest /usr/local/bin/tailscale /usr/local/bin/tailscale
COPY --from=tailscale/tailscale:latest /usr/local/bin/tailscaled /usr/local/bin/tailscaled
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PLAYWRIGHT_BROWSERS_PATH=/ms-playwright
ARG INSTALL_PLAYWRIGHT=true
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg curl && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt
# Chromium for permitted page rendering (lazy-loaded A+ images). Disable with --build-arg INSTALL_PLAYWRIGHT=false
RUN if [ "$INSTALL_PLAYWRIGHT" = "true" ]; then python -m playwright install --with-deps chromium && chmod -R a+rX /ms-playwright; fi
COPY app ./app
RUN useradd -m -u 10001 app && mkdir -p /data/media && chown -R app /data /app && chmod -R a+rX /app
# HOME that works for any UID (LOCAL_UID override when media is saved to a folder on your computer)
ENV HOME=/tmp
USER app
EXPOSE 8000
CMD ["sh", "-c", "tailscaled --tun=userspace-networking --state=mem: --socket=/tmp/tailscaled.sock --socks5-server=127.0.0.1:1055 & sleep 5; tailscale --socket=/tmp/tailscaled.sock up --auth-key=\"$TS_AUTHKEY\" --hostname=render-backend --accept-dns=false --timeout=60s && tailscale --socket=/tmp/tailscaled.sock status && exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]



# FROM python:3.12-slim AS base

# ENV PYTHONDONTWRITEBYTECODE=1 \
#     PYTHONUNBUFFERED=1 \
#     PIP_NO_CACHE_DIR=1 \
#     PLAYWRIGHT_BROWSERS_PATH=/ms-playwright

# ARG INSTALL_PLAYWRIGHT=true

# RUN apt-get update && apt-get install -y \
#     --no-install-recommends ffmpeg curl \
#     && rm -rf /var/lib/apt/lists/*

# # Tailscale
# COPY --from=tailscale/tailscale:latest /usr/local/bin/tailscale /usr/local/bin/tailscale
# COPY --from=tailscale/tailscale:latest /usr/local/bin/tailscaled /usr/local/bin/tailscaled

# # TCP forwarding
# COPY --from=gogost/gost:latest /bin/gost /usr/local/bin/gost

# WORKDIR /app

# COPY requirements.txt .
# RUN pip install -r requirements.txt

# RUN if [ "$INSTALL_PLAYWRIGHT" = "true" ]; then \
#     python -m playwright install --with-deps chromium \
#     && chmod -R a+rX /ms-playwright; fi

# COPY app ./app

# RUN useradd -m -u 10001 app \
#     && mkdir -p /data/media \
#     && chown -R app /data /app \
#     && chmod -R a+rX /app

# ENV HOME=/tmp

# USER app

# EXPOSE 8000

# CMD ["sh", "-ec", "\
#     tailscaled \
#         --tun=userspace-networking \
#         --state=mem: \
#         --socket=/tmp/tailscaled.sock \
#         --socks5-server=127.0.0.1:1055 & \
#     sleep 5; \
#     tailscale --socket=/tmp/tailscaled.sock up \
#         --auth-key=\"$TS_AUTHKEY\" \
#         --hostname=render-backend \
#         --accept-dns=false \
#         --timeout=60s; \
#     echo 'TAILSCALE CONNECTED'; \
#     gost \
#         -L tcp://127.0.0.1:15432/100.110.48.65:5432 \
#         -L tcp://127.0.0.1:16379/100.110.48.65:6379 \
#         -L tcp://127.0.0.1:19000/100.110.48.65:9000 \
#         -F 'socks5://127.0.0.1:1055?notls=true' & \
#     sleep 3; \
#     echo 'TCP FORWARDING STARTED'; \
#     exec uvicorn app.main:app \
#         --host 0.0.0.0 \
#         --port ${PORT:-8000} \
#         --proxy-headers \
#         --forwarded-allow-ips '*'"]