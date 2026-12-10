// ONE-TIME SETUP
// Creates two Azure identities that GitHub Actions can use without passwords.
// OIDC allows GitHub to authenticate with Azure using temporary tokens.
// Role-based access control (RBAC) limits what each identity can do.

// Run once using Azure CLI before running GitHub Actions.
// Use a separate resource group for this project.
targetScope = 'resourceGroup'
param location string = resourceGroup().location
@minLength(3)
@maxLength(16)
param prefix string = 'gamepub'
var suffix = uniqueString(resourceGroup().id)

// Identity for creating resources and assigning roles.
resource infrastructureIdentity 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: '${prefix}-infra-${suffix}'
  location: location
}
// Allow deployments from the specified GitHub environment.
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

// Use a separate identity for publishing to the web app and asset container.
resource publisherIdentity 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: '${prefix}-github-${suffix}'
  location: location
}
// Allow publishing only from the main branch.
resource publisherTrust 'Microsoft.ManagedIdentity/userAssignedIdentities/federatedIdentityCredentials@2023-01-31' = {
  parent: publisherIdentity
  name: 'github-main'
  properties: {
    issuer: 'https://token.actions.githubusercontent.com'
    subject: 'repo:bubster79@83803644/game-publisher@1489232994:ref:refs/heads/main'
    audiences: ['api://AzureADTokenExchange']
  }
}

// Copy these values to GitHub Actions repository variables.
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
