#!/usr/bin/env bash
# Starts a built package the way `uvx stuckpoint` does: from another folder, and without a browser yet.
set -euo pipefail
package=$(realpath "$1")
export HOME=$(mktemp -d)
cd "$(mktemp -d)"

uvx --from "$package" stuckpoint --version
uvx --from "$package" stuckpoint --no-browser --port 8799 &
trap 'kill %1' EXIT
for _ in $(seq 120); do
  sleep 1
  page=$(curl --silent --fail http://127.0.0.1:8799/) && break
done
grep --quiet "Stuckpoint" <<< "$page"
curl --silent --fail --output /dev/null http://127.0.0.1:8799/api/personas
test -d "$HOME/.stuckpoint"
test -z "$(ls -A)"  # nothing is left in the folder it was started from
echo "The package works."
