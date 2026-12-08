#!/usr/bin/env bash
source "$(dirname "$0")/common.sh"
os="$(uname -s | tr '[:upper:]' '[:lower:]')"
case "$(uname -m)" in arm64|aarch64) arch=arm64;; x86_64) arch=amd64;; *) exit 1;; esac
dest="$ROOT/.local/k8s/tools"
mkdir -p "$dest"
download() {
  local repo="$1" tag="$2" asset="$3" sums="$4"
  curl --retry 3 -fsSL "https://github.com/$repo/releases/download/$tag/$asset" -o "$dest/$asset"
  curl --retry 3 -fsSL "https://github.com/$repo/releases/download/$tag/$sums" -o "$dest/$sums"
  python3 - "$dest/$asset" "$dest/$sums" <<'PY'
import hashlib, pathlib, sys
p=pathlib.Path(sys.argv[1]); digest=hashlib.sha256(p.read_bytes()).hexdigest()
assert any(line.split()[0]==digest and p.name in line for line in pathlib.Path(sys.argv[2]).read_text().splitlines()), 'Checksum mismatch'
print(p.name + ': checksum verified')
PY
}
download k3d-io/k3d v5.9.0 "k3d-$os-$arch" checksums.txt
cp "$dest/k3d-$os-$arch" "$dest/k3d"
download yannh/kubeconform v0.8.0 "kubeconform-$os-$arch.tar.gz" CHECKSUMS
tar -xzf "$dest/kubeconform-$os-$arch.tar.gz" -C "$dest" kubeconform
chmod +x "$dest/k3d" "$dest/kubeconform"
