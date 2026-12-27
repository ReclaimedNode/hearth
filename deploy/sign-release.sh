#!/usr/bin/env bash
# Sign release manifests with the release key, on the signer's own computer (1.26.0). The private key never leaves it.
#
#   ./sign-release.sh FOLDER          signs every FOLDER/*.txt that has no .sig yet
#   ./sign-release.sh --new-key       makes the release key once: ~/.ssh/hearth_release (asks for a passphrase)
#                                     and prints the line for deploy/release-signers
set -euo pipefail
KEY="${HEARTH_RELEASE_KEY:-$HOME/.ssh/hearth_release}"
if [ "${1:-}" = "--new-key" ]; then
  [ -e "$KEY" ] && { echo "$KEY already exists; not replacing it"; exit 1; }
  ssh-keygen -t ed25519 -f "$KEY" -C "hearth-release"
  echo; echo "Put this line in deploy/release-signers (it is the PUBLIC key; safe to share):"
  echo "hearth-release namespaces=\"hearth-release\" $(cut -d' ' -f1,2 "$KEY.pub") hearth-release"
  exit 0
fi
dir="${1:?usage: sign-release.sh FOLDER  (or --new-key)}"
n=0
for m in "$dir"/*.txt; do
  [ -e "$m" ] || continue
  [ -e "$m.sig" ] && continue
  head -1 "$m" | grep -qx "hearth-release 1" || { echo "skipped $m (not a release manifest)"; continue; }
  echo "== $(basename "$m")"; cat "$m"
  ssh-keygen -Y sign -f "$KEY" -n hearth-release "$m"
  n=$((n+1))
done
echo "signed $n manifest(s)"
