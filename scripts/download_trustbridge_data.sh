#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
REVISION="7426fddbd9aaa0973b538f77dbce025fbdf29871"
SOURCE_DIR="$ROOT/data/source-download"
mkdir -p "$SOURCE_DIR"
for discom in BRPL BYPL TPDDL; do
  curl --fail --location --silent --show-error \
    "https://raw.githubusercontent.com/TrustBridge-Foundation/AnalysingPowerOutage_Delhi_2024-25/$REVISION/outages_${discom}.csv" \
    --output "$SOURCE_DIR/outages_${discom}.csv"
done
python "$ROOT/scripts/build_historical_summary.py" "$SOURCE_DIR" "$ROOT/data/trustbridge-summary.json"
mkdir -p "$ROOT/frontend/public/data"
cp "$ROOT/data/trustbridge-summary.json" "$ROOT/frontend/public/data/trustbridge-summary.json"
cp "$ROOT/data/trustbridge-summary.json" "$ROOT/backend/app/trustbridge-summary.json"
