#!/usr/bin/env bash
# Deploys everything to Azure. Run it in Azure Cloud Shell (Bash):
#   bash scripts/deploy.sh
# To choose a region yourself:
#   LOCATION=polandcentral bash scripts/deploy.sh
set -euo pipefail
cd "$(dirname "$0")/.."

export RESOURCE_GROUP="${RESOURCE_GROUP:-course-registration}"

# Student subscriptions may only use a few regions, listed in an Azure policy.
if [ -z "${LOCATION:-}" ]; then
  allowed=$(az policy assignment list \
    --query "[].parameters.listOfAllowedLocations.value[]" --output tsv)
  LOCATION=$(echo "$allowed" | head -n 1)
  for region in swedencentral polandcentral germanywestcentral italynorth \
                francecentral spaincentral norwayeast uksouth; do
    if echo "$allowed" | grep -qx "$region"; then LOCATION=$region; break; fi
  done
  LOCATION="${LOCATION:-swedencentral}"
fi
echo "Region: $LOCATION, resource group: $RESOURCE_GROUP"

echo "1/6 Enabling the Azure services (the first time takes a few minutes)"
for provider in Microsoft.Web Microsoft.Sql Microsoft.Logic Microsoft.EventGrid \
                Microsoft.Storage Microsoft.Insights Microsoft.OperationalInsights; do
  az provider register --namespace "$provider" --wait
done

echo "2/6 Creating storage, database and function app"
az group create --name "$RESOURCE_GROUP" --location "$LOCATION" --output none
# The password is only stored in the settings of the function app.
outputs=$(az deployment group create --resource-group "$RESOURCE_GROUP" \
  --name main --template-file infra/main.bicep \
  --parameters location="$LOCATION" sqlPassword="Aa1-$(python3 -c 'import secrets; print(secrets.token_hex(20))')" \
  --query "[properties.outputs.functionAppName.value, properties.outputs.storageAccountName.value]" \
  --output tsv)
app=$(echo "$outputs" | sed -n 1p)
storage=$(echo "$outputs" | sed -n 2p)

echo "3/6 Uploading the function code"
rm -f /tmp/function_app.zip
python3 -m zipfile -c /tmp/function_app.zip function_app/*
az functionapp deployment source config-zip --resource-group "$RESOURCE_GROUP" \
  --name "$app" --src /tmp/function_app.zip --build-remote true --output none

echo "4/6 Waiting for the functions"
for attempt in $(seq 1 30); do
  count=$(az functionapp function list --resource-group "$RESOURCE_GROUP" \
    --name "$app" --query "length(@)" --output tsv 2>/dev/null || echo 0)
  if [ "${count:-0}" -ge 14 ]; then break; fi
  sleep 10
done
if [ "${count:-0}" -lt 14 ]; then
  echo "Only ${count:-0} of 14 functions are available. Run this script again." >&2
  exit 1
fi

echo "5/6 Creating the workflows and the upload event"
az deployment group create --resource-group "$RESOURCE_GROUP" \
  --name workflows --template-file infra/workflows.bicep \
  --parameters location="$LOCATION" functionAppName="$app" storageAccountName="$storage" \
  --output none

echo "6/6 Creating the tables and the sample data"
python3 -m venv .venv
.venv/bin/pip install --quiet -r scripts/requirements.txt
.venv/bin/python scripts/setup_database.py

echo
echo "Done. Next: source .venv/bin/activate"
