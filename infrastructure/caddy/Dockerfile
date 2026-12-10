FROM caddy:2.11.9-builder-alpine@sha256:eb9c50343f779a125fd9d5fc3fbafcde2bafb6d61454af0bdad174f3a4eb6ae6 AS builder

RUN GOFLAGS=-p=2 xcaddy build v2.11.9 \
    --replace golang.org/x/net@v0.60.0=golang.org/x/net@v0.63.0 \
    --replace github.com/go-jose/go-jose/v3=github.com/go-jose/go-jose/v4@v4.1.9 \
    --output /usr/bin/caddy

FROM caddy:2.11.9-alpine@sha256:003a97808e781aa9f7e75cc2f43d34d461099031faf5e20faefb9f61126836f0
COPY --from=builder /usr/bin/caddy /usr/bin/caddy

RUN apk upgrade --no-cache \
    && chown -R 10001:10001 /data /config
USER 10001:10001
