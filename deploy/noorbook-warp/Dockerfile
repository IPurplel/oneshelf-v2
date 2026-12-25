# Official headless Cloudflare client. Only its loopback SOCKS listener is forwarded.
FROM debian:bookworm-slim
RUN set -eux; \
    apt-get update; \
    apt-get install -y --no-install-recommends ca-certificates curl gpg socat dbus; \
    curl -fsSL https://pkg.cloudflareclient.com/pubkey.gpg -o /tmp/cloudflare.asc; \
    gpg --dearmor -o /usr/share/keyrings/cloudflare.gpg /tmp/cloudflare.asc; \
    echo 'deb [signed-by=/usr/share/keyrings/cloudflare.gpg] https://pkg.cloudflareclient.com/ bookworm main' > /etc/apt/sources.list.d/cloudflare.list; \
    apt-get update; \
    apt-get install -y --no-install-recommends cloudflare-mesh; \
    apt-get clean; \
    rm -rf /var/lib/apt/lists/*
COPY start.sh /start.sh
ENTRYPOINT ["/bin/bash", "/start.sh"]
