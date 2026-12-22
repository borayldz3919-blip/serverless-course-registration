#!/usr/bin/env bash
# Turns the scheduled report on or off: bash scripts/schedule.sh disable
set -euo pipefail
action="${1:-}"
if [ "$action" != enable ] && [ "$action" != disable ]; then
  echo "Usage: bash scripts/schedule.sh enable|disable" >&2
  exit 1
fi
az resource invoke-action --action "$action" --name reporting-workflow \
  --resource-group "${RESOURCE_GROUP:-course-registration}" \
  --resource-type Microsoft.Logic/workflows --output none
echo "Scheduled report: ${action}d"
