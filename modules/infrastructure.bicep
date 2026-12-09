// APPLICATION INFRASTRUCTURE
// Defines the compute, network, database, storage and their access controls.
// Managed identities are Azure-managed accounts for services, not people.

// Resource-group module: all application Azure infrastructure.
param location string = resourceGroup().location
@minLength(3)
@maxLength(16)
param prefix string = 'gamepub'
@secure()
@minLength(16)
param hostPassword string
@secure()
@minLength(32)
param appSecret string

@allowed(['basic', 'standard'])
param deploymentProfile string
param workspaceId string
param insightsConnectionString string

// Create unique Azure resource names from the resource group ID.
var suffix = uniqueString(resourceGroup().id)
var appName = '${prefix}-web-${suffix}'
var storageName = 'gp${suffix}'
var dbName = 'gamepublisher'

// 1. IDENTITIES
// Separate identities keep database setup, web runtime and publishing apart.
resource setupIdentity 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: '${prefix}-setup-${suffix}'
  location: location
}
resource runtimeIdentity 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: '${prefix}-runtime-${suffix}'
  location: location
}
// Bootstrap creates the publisher identity and its GitHub trust once.
resource githubIdentity 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' existing = {
  name: '${prefix}-github-${suffix}'
}

// 2. COMPUTE
// App Service plan: provides the Linux compute for the Flask application.
resource plan 'Microsoft.Web/serverfarms@2023-12-01' = {
  name: '${prefix}-plan-${suffix}'
  location: location
  kind: 'linux'
  // Basic keeps costs low; Standard supports the optional scaling rules.
  sku: {
    name: deploymentProfile == 'standard' ? 'S1' : 'B1'
    tier: deploymentProfile == 'standard' ? 'Standard' : 'Basic'
    capacity: 1
  }
  properties: {
    reserved: true
  }
}

// 3. NETWORKING
// Virtual network: gives the web app a controlled path to SQL.
resource vnet 'Microsoft.Network/virtualNetworks@2023-09-01' = {
  name: '${prefix}-vnet'
  location: location
  properties: {
    addressSpace: {
      addressPrefixes: ['10.42.0.0/16']
    }
  }
}

// Restrict inbound subnet traffic; App Service public HTTPS is handled by its
// managed front end, not by this outbound integration subnet.
// Keep required outbound HTTPS/DNS and Azure SQL redirect ports available.
resource nsg 'Microsoft.Network/networkSecurityGroups@2023-09-01' = {
  name: '${prefix}-app-nsg'
  location: location
  properties: {
    securityRules: [
      {
        name: 'AllowSqlGateway'
        properties: {
          priority: 100
          direction: 'Outbound'
          access: 'Allow'
          protocol: 'Tcp'
          sourcePortRange: '*'
          destinationPortRanges: ['1433', '11000-11999']
          sourceAddressPrefix: 'VirtualNetwork'
          destinationAddressPrefix: 'Sql'
        }
      }
      {
        name: 'AllowHttps'
        properties: {
          priority: 110
          direction: 'Outbound'
          access: 'Allow'
          protocol: 'Tcp'
          sourcePortRange: '*'
          destinationPortRange: '443'
          sourceAddressPrefix: 'VirtualNetwork'
          destinationAddressPrefix: '*'
        }
      }
      {
        name: 'AllowDns'
        properties: {
          priority: 120
          direction: 'Outbound'
          access: 'Allow'
          protocol: '*'
          sourcePortRange: '*'
          destinationPortRange: '53'
          sourceAddressPrefix: 'VirtualNetwork'
          destinationAddressPrefix: 'AzurePlatformDNS'
        }
      }
      {
        name: 'DenyOtherInternetOutbound'
        properties: {
          priority: 400
          direction: 'Outbound'
          access: 'Deny'
          protocol: '*'
          sourcePortRange: '*'
          destinationPortRange: '*'
          sourceAddressPrefix: '*'
          destinationAddressPrefix: 'Internet'
        }
      }
      {
        name: 'DenyUnsolicitedInbound'
        properties: {
          priority: 400
          direction: 'Inbound'
          access: 'Deny'
          protocol: '*'
          sourcePortRange: '*'
          destinationPortRange: '*'
          sourceAddressPrefix: '*'
          destinationAddressPrefix: '*'
        }
      }
    ]
  }
}

// App Service uses the subnet for outbound traffic, not public inbound HTTPS.
// The /26 subnet leaves addresses available for additional instances.
// Delegate this subnet to App Service and enable the SQL service endpoint.
resource subnet 'Microsoft.Network/virtualNetworks/subnets@2023-09-01' = {
  parent: vnet
  name: 'app-integration'
  properties: {
    addressPrefix: '10.42.1.0/26'
    networkSecurityGroup: {
      id: nsg.id
    }
    delegations: [
      {
        name: 'appservice'
        properties: {
          serviceName: 'Microsoft.Web/serverFarms'
        }
      }
    ]
    serviceEndpoints: [{ service: 'Microsoft.Sql' }]
  }
}

// 4. DATABASE
// SQL logical server: use Microsoft Entra authentication, not SQL passwords.
resource sql 'Microsoft.Sql/servers@2023-08-01' = {
  name: '${prefix}-sql-${suffix}'
  location: location
  properties: {
    version: '12.0'
    minimalTlsVersion: '1.2'
    publicNetworkAccess: 'Enabled'
    administrators: {
      administratorType: 'ActiveDirectory'
      principalType: 'Application'
      login: setupIdentity.name
      sid: setupIdentity.properties.principalId
      tenantId: subscription().tenantId
      azureADOnlyAuthentication: true
    }
  }
}

// A service endpoint allows SQL to recognize traffic from this subnet.
// SQL also requires an authorized database identity.
// Permit SQL connections from the App Service subnet.
resource sqlVnet 'Microsoft.Sql/servers/virtualNetworkRules@2023-08-01' = {
  parent: sql
  name: 'app-subnet'
  properties: {
    virtualNetworkSubnetId: subnet.id
    ignoreMissingVnetServiceEndpoint: false
  }
}

// The setup identity can temporarily open and close its own SQL firewall rule.
resource setupSqlRole 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: sql
  name: guid(sql.id, setupIdentity.id, 'sql-setup')
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', '6d8ee4ec-f05a-4a1d-8b00-a9b17e38b437')
    principalId: setupIdentity.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

// Basic database: stores sessions, teams, station progress and feedback.
resource database 'Microsoft.Sql/servers/databases@2023-08-01' = {
  parent: sql
  name: dbName
  location: location
  sku: {
    name: 'Basic'
    tier: 'Basic'
    capacity: 5
  }
  properties: {
    maxSizeBytes: 2147483648
  }
}

// 5. STORAGE
// Storage account: holds generated game images, video and other static assets.
resource storage 'Microsoft.Storage/storageAccounts@2023-05-01' = {
  name: storageName
  location: location
  kind: 'StorageV2'
  sku: {
    name: 'Standard_LRS'
  }
  properties: {
    accessTier: 'Hot'
    minimumTlsVersion: 'TLS1_2'
    supportsHttpsTrafficOnly: true
    allowBlobPublicAccess: false
    allowSharedKeyAccess: false
    publicNetworkAccess: 'Enabled'
  }
}

// Create a private blob container for the assets.
resource blobService 'Microsoft.Storage/storageAccounts/blobServices@2023-05-01' = {
  parent: storage
  name: 'default'
}
resource assets 'Microsoft.Storage/storageAccounts/blobServices/containers@2023-05-01' = {
  parent: blobService
  name: 'game-assets'
  properties: {
    publicAccess: 'None'
  }
}

// 6. APPLICATION
// Linux web app: runs Flask and receives a user-assigned managed identity.
resource web 'Microsoft.Web/sites@2023-12-01' = {
  name: appName
  location: location
  kind: 'app,linux'
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: {
      '${runtimeIdentity.id}': {}
    }
  }
  properties: {
    serverFarmId: plan.id
    httpsOnly: true
    virtualNetworkSubnetId: subnet.id
    vnetRouteAllEnabled: true
    // Configure the Python runtime, startup command and application settings.
    siteConfig: {
      linuxFxVersion: 'PYTHON|3.12'
      appCommandLine: 'gunicorn --bind=0.0.0.0:8000 --workers=2 --threads=4 --timeout 120 app:app'
      alwaysOn: true
      healthCheckPath: '/health'
      httpLoggingEnabled: false
      minTlsVersion: '1.2'
      ftpsState: 'Disabled'
      appSettings: [
        {
          name: 'SCM_DO_BUILD_DURING_DEPLOYMENT'
          value: 'true'
        }
        {
          name: 'ENABLE_ORYX_BUILD'
          value: 'true'
        }
        {
          name: 'AZURE_CLIENT_ID'
          value: runtimeIdentity.properties.clientId
        }
        {
          name: 'SQL_SERVER'
          value: sql.properties.fullyQualifiedDomainName
        }
        {
          name: 'SQL_DATABASE'
          value: database.name
        }
        {
          name: 'BLOB_ACCOUNT_URL'
          value: storage.properties.primaryEndpoints.blob
        }
        {
          name: 'BLOB_CONTAINER'
          value: assets.name
        }
        {
          name: 'HOST_PASSWORD'
          value: hostPassword
        }
        {
          name: 'APPLICATIONINSIGHTS_CONNECTION_STRING'
          value: insightsConnectionString
        }
        {
          name: 'APP_SECRET'
          value: appSecret
        }
      ]
    }
  }
  dependsOn: [sqlVnet]
}

// 7. ACCESS PERMISSIONS
// Disable password-based deployment; GitHub uses Entra OIDC instead.
resource scmPolicy 'Microsoft.Web/sites/basicPublishingCredentialsPolicies@2023-12-01' = {
  parent: web
  name: 'scm'
  properties: {
    allow: false
  }
}

// Disable FTP publishing credentials.
resource ftpPolicy 'Microsoft.Web/sites/basicPublishingCredentialsPolicies@2023-12-01' = {
  parent: web
  name: 'ftp'
  properties: {
    allow: false
  }
}

// Allow the web app to read private game assets using its identity.
resource reader 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: assets
  name: guid(assets.id, web.id, 'reader')
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', '2a2b9908-6ea1-4ae2-8e65-a410df84e7d1')
    principalId: runtimeIdentity.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

// Allow the GitHub deployment identity to upload game assets.
resource publisher 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: assets
  name: guid(assets.id, githubIdentity.properties.principalId, 'publisher')
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', 'ba92f5b4-2d11-453d-a403-e96b0029c9fe')
    principalId: githubIdentity.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

// Allow GitHub to deploy the application code to this web app only.
resource webPublisher 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: web
  name: guid(web.id, githubIdentity.properties.principalId, 'webPublisher')
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', 'de139f84-1756-47ae-9be6-808fbbe84772') // Website Contributor
    principalId: githubIdentity.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

// 8. MONITORING
// Centralize safe console/platform logs and aggregate platform metrics.
// Do not collect HTTP access logs, which may contain station-link tokens.
resource webDiagnostics 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = {
  name: 'game-monitoring'
  scope: web
  properties: {
    workspaceId: workspaceId
    logAnalyticsDestinationType: 'Dedicated'
    logs: [
      {
        category: 'AppServiceConsoleLogs'
        enabled: true
      }
      {
        category: 'AppServicePlatformLogs'
        enabled: true
      }
    ]
    metrics: [{
      category: 'AllMetrics'
      enabled: true
    }]
  }
}
resource planDiagnostics 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = {
  name: 'game-monitoring'
  scope: plan
  properties: {
    workspaceId: workspaceId
    metrics: [{
      category: 'AllMetrics'
      enabled: true
    }]
  }
}
// SQL and storage send metrics, not detailed query or asset-access logs.
resource sqlDiagnostics 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = {
  name: 'game-monitoring'
  scope: database
  properties: {
    workspaceId: workspaceId
    metrics: [{
      category: 'AllMetrics'
      enabled: true
    }]
  }
}
resource blobDiagnostics 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = {
  name: 'game-monitoring'
  scope: blobService
  properties: {
    workspaceId: workspaceId
    metrics: [{
      category: 'Transaction'
      enabled: true
    }]
  }
}

// 9. OUTPUTS
// Return resource names and the host dashboard URL.
output webAppName string = web.name
output dashboardUrl string = 'https://${web.properties.defaultHostName}/host/'
output storageAccountName string = storage.name
output sqlServerName string = sql.name
output sqlDatabaseName string = database.name
output runtimeClientId string = runtimeIdentity.properties.clientId
output setupIdentityName string = setupIdentity.name
output setupClientId string = setupIdentity.properties.clientId
output githubClientId string = githubIdentity.properties.clientId
output sqlServerFqdn string = sql.properties.fullyQualifiedDomainName

output planName string = plan.name
output planId string = plan.id
output webId string = web.id
output databaseId string = database.id
