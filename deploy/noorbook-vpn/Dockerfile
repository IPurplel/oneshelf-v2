FROM alpine:3.22 AS download
ARG TARGETARCH
ADD https://github.com/windtf/wireproxy/releases/download/v1.1.3/wireproxy_linux_${TARGETARCH}.tar.gz /tmp/wireproxy.tar.gz
RUN case "$TARGETARCH" in \
      amd64) checksum=e88c1d090740373fc606c1bafd81d9a5eadc642cce5667616e20e9d7a444f51c ;; \
      arm64) checksum=370e00bd2167960d1ecd1c3c1439715bbaa94a0a110a2040468670c9af6021b6 ;; \
      *) exit 1 ;; \
    esac && echo "$checksum  /tmp/wireproxy.tar.gz" | sha256sum -c - && \
    tar -xzf /tmp/wireproxy.tar.gz -C /usr/local/bin wireproxy

FROM alpine:3.22
COPY --from=download /usr/local/bin/wireproxy /usr/local/bin/wireproxy
COPY --chmod=555 wireproxy.conf start.sh validate-dns.awk /etc/wireproxy/
ENTRYPOINT ["sh", "/etc/wireproxy/start.sh"]
