#!/usr/bin/env sh
set -eu

runtime_api_base_url="${API_BASE_URL:-${VITE_API_BASE_URL:-}}"

# Ensure a scheme is present and strip any trailing slash.
normalize_origin() {
  case "$1" in
    http://*|https://*) printf '%s' "${1%/}" ;;
    *) printf 'http://%s' "${1%/}" ;;
  esac
}

metrics_backend_origin="$(normalize_origin "${METRICS_BACKEND_ORIGIN:-http://127.0.0.1:8000}")"
backend_origin="$(normalize_origin "${BACKEND_ORIGIN:-${METRICS_BACKEND_ORIGIN:-http://127.0.0.1:8000}}")"
line_separator_char="$(printf '\342\200\250')"
paragraph_separator_char="$(printf '\342\200\251')"
escaped_runtime_api_base_url="$(
  printf '%s' "${runtime_api_base_url}" | awk 'BEGIN { first = 1 } {
    gsub(/\\/, "\\\\")
    gsub(/"/, "\\\"")
    gsub(/\r/, "\\r")
    if (!first) {
      printf "\\n"
    }
    printf "%s", $0
    first = 0
  }' | sed "s/${line_separator_char}/\\\\u2028/g; s/${paragraph_separator_char}/\\\\u2029/g"
)"

escape_sed() {
  printf '%s' "$1" | sed 's/\\/\\\\/g; s/[&|]/\\&/g'
}

# With Docker's own name server, look the backend up on each request: it gets a new address
# when it is updated. Elsewhere (Kubernetes) the name is looked up once, when nginx starts.
proxy_to() {
  if grep -q '^nameserver 127\.0\.0\.11' /etc/resolv.conf 2>/dev/null; then
    printf 'resolver 127.0.0.11 valid=10s; set $backend_origin "%s"; proxy_pass $backend_origin;' "$1"
  else
    printf 'proxy_pass %s;' "$1"
  fi
}

trusted_proxies=""
set -f
for proxy in $(printf '%s' "${FORWARDED_ALLOW_IPS:-}" | tr ',' ' '); do
  case "${proxy}" in
    '*') trusted_proxies="${trusted_proxies}set_real_ip_from 0.0.0.0/0; set_real_ip_from ::/0; " ;;
    *[!0-9a-fA-F.:/]*) echo "FORWARDED_ALLOW_IPS: ignoring '${proxy}', which is not an address" >&2 ;;
    *) trusted_proxies="${trusted_proxies}set_real_ip_from ${proxy}; " ;;
  esac
done
set +f

max_upload_mb="${STORAGE_MAX_UPLOAD_MB:-25}"
case "${max_upload_mb}" in
  *[!0-9]*) max_upload_mb=25 ;;
esac

sed -i \
  -e "s|__TRUSTED_PROXIES__|$(escape_sed "${trusted_proxies}")|g" \
  -e "s|__MAX_BODY_MB__|$((max_upload_mb + 5))|g" \
  -e "s|__METRICS_PROXY__|$(escape_sed "$(proxy_to "${metrics_backend_origin}")")|g" \
  -e "s|__BACKEND_PROXY__|$(escape_sed "$(proxy_to "${backend_origin}")")|g" \
  /etc/nginx/conf.d/default.conf

cat > /usr/share/nginx/html/env-config.js <<EOF
window.__APP_CONFIG__ = Object.assign(
  {
    API_BASE_URL: "${escaped_runtime_api_base_url}",
  },
  window.__APP_CONFIG__ || {}
)
EOF
