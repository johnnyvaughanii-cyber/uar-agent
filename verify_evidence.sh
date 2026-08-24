#!/usr/bin/env bash
set -euo pipefail

ARCHIVE="$1"
IDENTITY="$2"
ISSUER="$3"

echo "Verifying: $ARCHIVE"
echo

echo "[1/3] Archive hash"
ARCHIVE_DIR=$(dirname "$ARCHIVE")
ARCHIVE_NAME=$(basename "$ARCHIVE")
(cd "$ARCHIVE_DIR" && sha256sum -c "${ARCHIVE_NAME}.sha256")

echo
echo "[2/3] Signature"
cosign verify-blob "$ARCHIVE" \
  --bundle "${ARCHIVE}.bundle" \
  --certificate-identity "$IDENTITY" \
  --certificate-oidc-issuer "$ISSUER"

echo
echo "[3/3] Bundle contents"
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT
tar -xzf "$ARCHIVE" -C "$WORK"
cd "$WORK"/*/
sha256sum -c SHA256SUMS.txt

echo
echo "CHAIN INTACT"