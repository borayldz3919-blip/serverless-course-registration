#!/usr/bin/env bash
# Deletes the resource group of this project, including all stored data.
# Other resource groups in the subscription are not touched.
set -euo pipefail
RESOURCE_GROUP="${RESOURCE_GROUP:-course-registration}"
az group delete --name "$RESOURCE_GROUP" --yes
echo "Resource group $RESOURCE_GROUP was deleted."
