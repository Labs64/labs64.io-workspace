# Group `repositories` (development/justfiles.md in labs64.io-docs). Imported by the justfile.

# Clone all ecosystem repositories (as siblings of this workspace)
[group('repositories')]
clone:
    #!/bin/bash
    for repo in {{REPOS}}; do
        if [ ! -d "{{ROOT}}/$repo" ]; then
            echo "Cloning $repo..."
            git clone "{{GITHUB_ORG}}/$repo.git" "{{ROOT}}/$repo"
        else
            echo "$repo already exists, skipping."
        fi
    done

# Pull the current branch (rebase, autostash) in every GitHub clone next to this workspace
[group('repositories')]
pull:
    #!/bin/bash
    failed=()
    while read -r dir; do
        name=$(basename "$dir")
        if ! git -C "$dir" rev-parse --abbrev-ref --symbolic-full-name '@{upstream}' >/dev/null 2>&1; then
            echo "Skipping $name (current branch has no upstream)."
            continue
        fi
        echo "Pulling $name..."
        git -C "$dir" pull --rebase --autostash || failed+=("$name")
    done < <(bash scripts/github-clones.sh "{{ROOT}}")
    if [ ${#failed[@]} -gt 0 ]; then
        echo >&2
        echo "Pull failed in: ${failed[*]}" >&2
        exit 1
    fi

# Show git status across every GitHub clone next to this workspace
[group('repositories')]
show-repos:
    #!/bin/bash
    while read -r dir; do
        echo "=== $(basename "$dir") ==="
        git -C "$dir" status -s
    done < <(bash scripts/github-clones.sh "{{ROOT}}")

# Show open pull requests across all GitHub clones next to this workspace (incl. private EE repos)
[group('repositories')]
list-prs:
    #!/bin/bash
    if ! command -v gh >/dev/null 2>&1; then
        echo "gh CLI not found" >&2
        exit 1
    fi
    list_prs() {
        local rows
        rows=$(gh pr list --state open --json number,title,headRefName,createdAt,url \
            --template '{{ "{{" }}range .{{ "}}" }}#{{ "{{" }}.number{{ "}}" }}{{ "{{" }}"\t"{{ "}}" }}{{ "{{" }}.title{{ "}}" }}{{ "{{" }}"\t"{{ "}}" }}{{ "{{" }}.headRefName{{ "}}" }}{{ "{{" }}"\t"{{ "}}" }}{{ "{{" }}.createdAt | timefmt "2006-01-02 15:04"{{ "}}" }}{{ "{{" }}"\t"{{ "}}" }}{{ "{{" }}.url{{ "}}" }}{{ "{{" }}"\n"{{ "}}" }}{{ "{{" }}end{{ "}}" }}')
        if [ -n "$rows" ]; then
            printf 'ID\tTITLE\tBRANCH\tCREATED AT\tLINK\n%s\n' "$rows" | column -t -s $'\t'
        fi
    }
    first=1
    while read -r dir; do
        [ "$first" = 1 ] || echo
        first=0
        echo "=== $(basename "$dir") ==="
        (cd "$dir" && list_prs)
    done < <(bash scripts/github-clones.sh "{{ROOT}}")

# Read-only: it changes no file in any repository (Renovate opens the updates). It does install the internal
# artifacts into ~/.m2 first, as `check-deps` does, so that Maven can resolve the parent poms. Internal io.labs64
# releases that are only in Labs64 Nexus are not seen. Needs Maven, pip and network access.
#
# List the newer Java and Python versions available in each repository
[group('repositories')]
list-updates:
    #!/usr/bin/env bash
    set -euo pipefail
    export VERBOSE=0
    ROOT="{{ROOT}}"
    source scripts/lib/progress.sh
    source scripts/lib/internal-deps.sh
    if [ -d "{{ROOT}}/labs64.io-commons" ]; then
        install_commons_dev
    else
        echo "skip: labs64.io-commons (not cloned, run 'just clone')"
    fi
    ensure_pinned_releases
    python3 scripts/list-updates.py --root "{{ROOT}}" {{REPOS}}
