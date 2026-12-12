#!/usr/bin/env bash
# Runs an all-in-one image and checks it the way a reader of docs/DOCKER.md would use it.
#   scripts/docker_smoke.sh novel-os:ci 0.0.1
set -euo pipefail
image="$1"; version="$2"; name="novel-os-smoke"; url="http://127.0.0.1:3999"; jar="$(mktemp)"
trap 'docker rm -f "$name" >/dev/null 2>&1 || true; docker volume rm "$name" >/dev/null 2>&1 || true; rm -f "$jar"' EXIT
fail() { echo "FAIL: $1"; docker logs "$name" 2>&1 | tail -40; exit 1; }
status() { curl -s -o /dev/null -w '%{http_code}' "$@" || true; }
start() {
  docker rm -f "$name" >/dev/null 2>&1 || true
  docker run -d --name "$name" -p 127.0.0.1:3999:3000 -v "$name":/app/data -e NOVEL_OS_PASSWORD=smoke-test-only "$image" >/dev/null
  for _ in $(seq 60); do [ "$(status "$url/api/health")" = 200 ] && return; sleep 1; done
  fail "the studio did not start"
}
login() { [ "$(status -c "$jar" -H 'Content-Type: application/json' -d '{"password":"smoke-test-only"}' "$url/api/auth/login")" = 200 ] || fail "could not sign in"; }

# Without a password a container must refuse to start.
if timeout 60 docker run --rm "$image" >/dev/null 2>&1; then fail "started without a password"; fi

start
curl -s "$url/api/health" | grep -q "\"$version\"" || fail "health does not report $version: $(curl -s "$url/api/health")"
[ "$(status "$url/")" = 200 ] || fail "the studio page did not load"
[ "$(status "$url/api/projects")" = 401 ] || fail "books are readable without signing in"
login
curl -sf -b "$jar" -H 'Content-Type: application/json' -d '{"title":"Smoke test"}' "$url/api/projects" >/dev/null || fail "could not create a book"
[ "$(docker exec "$name" id -u)" != 0 ] || fail "running as root"

# Books are in the volume, so they survive a new container.
start
login
curl -sf -b "$jar" "$url/api/projects" | grep -q "Smoke test" || fail "the book was lost with the old container"
echo "ok: $image $version"
