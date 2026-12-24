# shellcheck shell=bash
# Sourced by build-images.sh.

# Fail before the first build when the Docker daemon would refuse to push to the local registry.
# Docker Engine 29.10+ stops treating 127.0.0.0/8 as plain HTTP once `insecure-registries` is set
# explicitly in its configuration. Pulling an image that does not exist shows which protocol the
# daemon uses; every other outcome ("not found", for one) is left to the build and push to report.
require_http_registry() {
    local registry=$1 answer
    answer="$(docker pull "${registry}/labs64io-preflight:absent" 2>&1)" || true
    [[ "$answer" == *"server gave HTTP response to HTTPS client"* ]] || return 0

    cat >&2 <<MSG
ERROR: the Docker daemon speaks HTTPS to ${registry}, but the local registry is plain HTTP.
Your Docker configuration sets "insecure-registries", which since Docker Engine 29.10 removes the
implicit exception for loopback addresses. Add them to the list, keeping your own entries:

    "insecure-registries": ["127.0.0.0/8", "::1/128"]

Docker Desktop: Settings > Docker Engine, then Apply & restart. Linux: /etc/docker/daemon.json,
then restart Docker. After that, run the command again.
MSG
    return 1
}
