// ONE-TIME SETUP
// Creates two Azure identities that GitHub Actions can use without passwords.
// OpenID Connect (OIDC) lets Azure trust a short-lived token from GitHub.
// Role-based access control (RBAC) limits what each identity can do.

// Run once from your signed-in Azure CLI, before running GitHub Actions.
// Use a dedicated, authorized project resource group, never a shared group.
targetScope = 'resourceGroup'
param location string = resourceGroup().location
@minLength(3)
@maxLength(16)
param prefix string = 'gamepub'
var suffix = uniqueString(resourceGroup().id)

// Infrastructure identity can provision resources and assign scoped roles.
resource infrastructureIdentity 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: '${prefix}-infra-${suffix}'
  location: location
}
// Trust only the named GitHub environment for infrastructure deployments.
resource infrastructureTrust 'Microsoft.ManagedIdentity/userAssignedIdentities/federatedIdentityCredentials@2023-01-31' = {
  parent: infrastructureIdentity
  name: 'github-infrastructure'
  properties: {
    issuer: 'https://token.actions.githubusercontent.com'
        subject: 'repo:bubster79@83803644/game-publisher@1489232994:environment:infrastructure'
    audiences: ['api://AzureADTokenExchange']
  }
}
// Contributor creates and updates resources in this resource group.
resource contributor 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(resourceGroup().id, infrastructureIdentity.id, 'infra-contributor')
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', 'b24988ac-6180-42a0-ab88-20f7382dd24c')
    principalId: infrastructureIdentity.properties.principalId
    principalType: 'ServicePrincipal'
  }
}
// RBAC Administrator allows the pipeline to assign roles in this group.
resource rbacAdmin 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(resourceGroup().id, infrastructureIdentity.id, 'infra-rbac-admin')
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', 'f58310d9-a9f6-439a-9e8d-f62e7b41a168')
    principalId: infrastructureIdentity.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

// Routine publishing uses a different identity. Main.bicep grants access
// only to the application's web app and private asset container.
resource publisherIdentity 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: '${prefix}-github-${suffix}'
  location: location
}
// Routine publishing trusts only the main branch of the migration repo.
resource publisherTrust 'Microsoft.ManagedIdentity/userAssignedIdentities/federatedIdentityCredentials@2023-01-31' = {
  parent: publisherIdentity
  name: 'github-main'
  properties: {
    issuer: 'https://token.actions.githubusercontent.com'
    subject: 'repo:bubster79@83803644/game-publisher@1489232994:ref:refs/heads/main'
    audiences: ['api://AzureADTokenExchange']
  }
}

// Copy these non-secret values to the publisher's Actions variables once.
output githubVariables object = {
  AZURE_INFRA_CLIENT_ID: infrastructureIdentity.properties.clientId
  AZURE_CLIENT_ID: publisherIdentity.properties.clientId
  AZURE_TENANT_ID: subscription().tenantId
  AZURE_SUBSCRIPTION_ID: subscription().subscriptionId
  AZURE_RESOURCE_GROUP: resourceGroup().name
  AZURE_WEBAPP_NAME: '${prefix}-web-${suffix}'
  AZURE_STORAGE_ACCOUNT: 'gp${suffix}'
  AZURE_PREFIX: prefix
  AZURE_LOCATION: location
}
