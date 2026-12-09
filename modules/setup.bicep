// DATABASE INITIALIZATION
// This module runs setup.sh in a temporary Azure container. It creates the
// database tables and gives the web app permission to use them.

// Deployment scripts run inside Azure, not on the student's laptop.
param location string
param deploymentRun string
param setupIdentityName string
param setupClientId string
param runtimeClientId string
param sqlServerName string
param sqlServerFqdn string
param sqlDatabaseName string

resource setupIdentity 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' existing = {
  name: setupIdentityName
}

// Use the setup identity for SQL access and Azure CLI commands.
resource setup 'Microsoft.Resources/deploymentScripts@2023-08-01' = {
  name: 'initialize-database'
  location: location
  kind: 'AzureCLI'
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: {
      '${setupIdentity.id}': {}
    }
  }
  properties: {
    azCliVersion: '2.89.1'
    timeout: 'PT25M'
    retentionInterval: 'P1D'
    cleanupPreference: 'Always'
    forceUpdateTag: deploymentRun
    scriptContent: loadTextContent('../scripts/setup.sh')
    // Bicep reads the SQL files and passes them to the script as text.
    environmentVariables: [
      {
        name: 'SCHEMA_SQL'
        value: loadTextContent('../schema.sql')
      }
      {
        name: 'GRANT_SQL'
        value: loadTextContent('../grant_runtime.sql')
      }
      {
        name: 'RESOURCE_GROUP'
        value: resourceGroup().name
      }
      {
        name: 'SQL_SERVER'
        value: sqlServerName
      }
      {
        name: 'SQL_HOST'
        value: sqlServerFqdn
      }
      {
        name: 'SQL_DATABASE'
        value: sqlDatabaseName
      }
      {
        name: 'SETUP_CLIENT_ID'
        value: setupClientId
      }
      {
        name: 'RUNTIME_CLIENT_ID'
        value: runtimeClientId
      }
      {
        name: 'AZURE_SUBSCRIPTION_ID_VALUE'
        value: subscription().subscriptionId
      }
    ]
  }
}

output databaseInitialized bool = setup.properties.outputs.databaseInitialized
