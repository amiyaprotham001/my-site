FROM caddy:2.11.9-builder-alpine@sha256:eb9c50343f779a125fd9d5fc3fbafcde2bafb6d61454af0bdad174f3a4eb6ae6 AS builder

# Pin the upstream Caddy security dependency update (signed upstream commit).
# It removes go-jose/v3 via smallstep/certificates and updates go-jose/v4.
RUN GOFLAGS=-p=2 xcaddy build 31f9f0cb99491fdd1a27f82793b78d216c5b2a76 \
    --replace golang.org/x/net@v0.62.0=golang.org/x/net@v0.63.0 \
    --output /usr/bin/caddy

FROM caddy:2.11.9-alpine@sha256:003a97808e781aa9f7e75cc2f43d34d461099031faf5e20faefb9f61126836f0
COPY --from=builder /usr/bin/caddy /usr/bin/caddy

RUN apk upgrade --no-cache \
    && chown -R 10001:10001 /data /config
USER 10001:10001
