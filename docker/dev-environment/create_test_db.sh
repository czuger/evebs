#!/usr/bin/env bash
set -euo pipefail

script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
project_dir=$(cd -- "$script_dir/../.." && pwd)

docker compose -f "$script_dir/compose.yaml" up -d --wait
cd -- "$project_dir"
EVEBS_CONFIG_FILE="$script_dir/config.json" python scripts/create_user_and_db.py --test
