# shellcheck shell=bash
# Version checks for .devcontainer/post-create.sh: a tool is installed when it is missing *or* at a
# version other than the one tool-versions.env pins, so re-running the script upgrades a running
# container instead of keeping whatever it was built with.

# at_version <cmd> <version> <version args...>: true when <cmd> exists and reports <version>.
at_version() {
    local cmd=$1 want=$2 have
    shift 2
    command -v "$cmd" >/dev/null 2>&1 || return 1
    have="$("$cmd" "$@" 2>&1)" || return 1
    [[ "$have" == *"$want"* ]]
}

# helm_plugin <name> <version> <url> <version as the repository tags it>
helm_plugin() {
    local name=$1 want=$2 url=$3 tag=$4 have
    have="$(helm plugin list | awk -v n="$name" '$1 == n {print $2}')"
    [ "$have" = "$want" ] && return 0
    echo "Installing helm-$name plugin ${want}..."
    # `helm plugin install` refuses to replace an installed plugin.
    if [ -n "$have" ]; then helm plugin uninstall "$name"; fi
    helm plugin install --version "$tag" --verify=false "$url"
}
