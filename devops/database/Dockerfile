FROM postgis/postgis:18-3.7-alpine@sha256:a2472f8c7cc76e8cfbd2de0a77e7a206dc19298f841deb90938a7173d01bd579
# 1. Pull in Alpine security fixes (busybox, ssl_client, sqlite-libs, ...).
# 2. Replace gosu (Go 1.24.6 binary with stdlib CVEs) with Alpine's su-exec (C, same "user cmd args" CLI).
#    The shim lives in /usr/local/sbin (earlier on PATH) so /usr/local/bin/gosu is a clean deletion
#    that scanners honour; overwriting it in place leaves the base-layer binary reported.
RUN apk upgrade --no-cache \
 && apk add --no-cache su-exec \
 && rm -f /usr/local/bin/gosu \
 && mkdir -p /usr/local/sbin \
 && ln -s /sbin/su-exec /usr/local/sbin/gosu
