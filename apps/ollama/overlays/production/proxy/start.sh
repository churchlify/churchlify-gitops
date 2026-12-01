#!/bin/sh
set -eu
umask 077
for name in codex mantu; do
  file="/credentials/$name"
  [ -f "$file" ] || { echo 'Invalid credential configuration' >&2; exit 1; }
  [ "$(wc -c < "$file" | tr -d ' ')" = 64 ] || { echo 'Invalid credential configuration' >&2; exit 1; }
  LC_ALL=C grep -Eq '^[0-9a-f]{64}$' "$file" || { echo 'Invalid credential configuration' >&2; exit 1; }
done
codex=$(cat /credentials/codex)
mantu=$(cat /credentials/mantu)
[ "$codex" != "$mantu" ] || { echo 'Invalid credential configuration' >&2; exit 1; }
printf 'map $http_authorization $identity { default ""; ~^Bearer\\ %s$ codex; ~^Bearer\\ %s$ mantu; }\n' "$codex" "$mantu" > /runtime/auth.conf
unset codex mantu
nginx -t -c /config/nginx.conf >/dev/null 2>&1 || { echo 'NGINX configuration invalid' >&2; exit 1; }
exec nginx -c /config/nginx.conf -g 'daemon off;'