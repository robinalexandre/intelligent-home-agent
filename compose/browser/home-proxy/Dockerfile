# browser-home-proxy (compose/browser-home.yml): tinyproxy in browser-home's network.
FROM alpine:3.20
RUN apk add --no-cache tinyproxy iproute2
COPY start.sh /start.sh
ENTRYPOINT ["/bin/sh", "/start.sh"]
