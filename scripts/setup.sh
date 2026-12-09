#!/usr/bin/env bash
# DATABASE SETUP: download sqlcmd, allow temporary access, create tables,
# grant permissions and close temporary access before publishing.
# Run by main.bicep inside an Azure deployment script container.
# Stop on errors, missing variables or failed pipeline commands.
set -euo pipefail

# Download Microsoft's Go version of sqlcmd (no ODBC installation needed here).
# Use a temporary directory for the SQL tool and scripts.
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
curl -fsSL --retry 3 --max-time 120 \
    'https://github.com/microsoft/go-sqlcmd/releases/download/v1.10.0/sqlcmd-linux-amd64.tar.bz2' \
    -o "$work/sqlcmd.tar.bz2"
# Verify the pinned release against Microsoft's published SHA-256 digest.
printf '%s  %s\n' '92516d98c63d99b0994de5b61350c91f6915f9b76f139a59039fbcb225c2e987' "$work/sqlcmd.tar.bz2" | sha256sum -c -
python3 -m tarfile -e "$work/sqlcmd.tar.bz2" "$work"
sqlcmd=$(find "$work" -type f -name sqlcmd -print -quit)
test -n "$sqlcmd"
chmod +x "$sqlcmd"
printf '%s\n' "$SCHEMA_SQL" > "$work/schema.sql"
printf '%s\n' "$GRANT_SQL" > "$work/grants.sql"

# Select the same subscription that Bicep is deploying into.
az account set --subscription "$AZURE_SUBSCRIPTION_ID_VALUE"

# Allow only this container's public IP during database initialization.
# No permanent "Allow Azure services" firewall exception is needed.
admin_ip=$(curl -4fsS --max-time 30 https://api.ipify.org)
python3 -c 'import ipaddress,sys; a=ipaddress.IPv4Address(sys.argv[1]); assert a.is_global' "$admin_ip"
rule='temporary-schema-admin'
remove_firewall() {
    az sql server firewall-rule delete --resource-group "$RESOURCE_GROUP" \
        --server "$SQL_SERVER" \
        --name "$rule" \
        --only-show-errors --output none
}
# Attempt cleanup on errors as well as success.
trap 'remove_firewall || echo "WARNING: check temporary SQL firewall rule" >&2; rm -rf "$work"' EXIT

# Retry because a newly assigned Azure role is not always active immediately.
# RBAC permissions can take a few minutes to become active.
for attempt in {1..20}; do
    if az sql server firewall-rule create --resource-group "$RESOURCE_GROUP" \
        --server "$SQL_SERVER" \
        --name "$rule" \
        --start-ip-address "$admin_ip" \
        --end-ip-address "$admin_ip" --only-show-errors --output none; then
        break
    fi
    [[ "$attempt" != 20 ]] || exit 1
    sleep 15
done

# Create tables and grant the separate web runtime identity access.
# Retry while the firewall and new Entra administrator propagate.
for attempt in {1..12}; do
    if "$sqlcmd" -S "$SQL_HOST,1433" -d "$SQL_DATABASE" \
        --authentication-method ActiveDirectoryManagedIdentity \
        -U "$SETUP_CLIENT_ID" \
        -N true -b -l 20 -i "$work/schema.sql"; then
        break
    fi
    [[ "$attempt" != 12 ]] || exit 1
    sleep 15
done
"$sqlcmd" -S "$SQL_HOST,1433" -d "$SQL_DATABASE" \
    --authentication-method ActiveDirectoryManagedIdentity \
    -U "$SETUP_CLIENT_ID" \
    -N true -b -l 20 -i "$work/grants.sql" -v "RuntimeClientId=$RUNTIME_CLIENT_ID"

# Close SQL bootstrap access before returning to the CI/CD pipeline.
remove_firewall
trap 'rm -rf "$work"' EXIT

# Report database initialization to Bicep. No GitHub API calls are needed.
printf '%s\n' '{"databaseInitialized":true}' > "$AZ_SCRIPTS_OUTPUT_PATH"
