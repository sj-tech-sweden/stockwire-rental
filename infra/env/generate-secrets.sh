#!/usr/bin/env bash
# Create infra/env/.env if it is missing, and fill in the secrets that are still empty.
# Safe to run again: a secret that already has a value is never changed.
set -euo pipefail

env_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
env_file="${ENV_FILE:-$env_dir/.env}"

if [ ! -f "$env_file" ]; then
  cp "$env_dir/.env.example" "$env_file"
  echo "Created $env_file"
fi
chmod 600 "$env_file"
# An existing file may not end with a newline.
[ -z "$(tail -c 1 "$env_file")" ] || echo >> "$env_file"

for name in JWT_SECRET_KEY API_KEY_PEPPER PASSWORD_PEPPER; do
  if grep -Eq "^${name}=.+" "$env_file"; then
    echo "$name is already set"
    continue
  fi
  value="$(od -An -N48 -tx1 /dev/urandom | tr -d ' \n')"
  tmp="$(mktemp "$env_file.XXXXXX")"
  grep -Ev "^${name}=" "$env_file" > "$tmp" || true
  echo "${name}=${value}" >> "$tmp"
  chmod 600 "$tmp"
  mv "$tmp" "$env_file"
  echo "$name generated"
done
