// MAIN DEPLOYMENT
// GitHub Actions runs this file to deploy Azure resources. Modules can use outputs from other modules.

// Run after the one-time identity setup.
targetScope = 'resourceGroup'

param location string = resourceGroup().location
@minLength(3)
@maxLength(16)
param prefix string = 'gamepub'

// Basic is the default plan. Standard supports autoscaling
@allowed(['basic', 'standard'])
param deploymentProfile string = 'basic'
@description('Optional email for metric alerts and budget notifications.')
param alertEmail string = ''
@minValue(0)
param monthlyBudget int = 0
param budgetStartDate string = utcNow('yyyy-MM-01T00:00:00Z')

// Secrets are provided through GitHub Actions environment secrets.
@secure()
@minLength(16)
param hostPassword string
@secure()
@minLength(32)
param appSecret string

// Use a new timestamp to run the setup script on each deployment.
param deploymentRun string = utcNow()

// Create Log Analytics and Application Insights before the web app.
module monitoring 'modules/monitoring.bicep' = {
  name: 'game-publisher-monitoring'
  params: {
    location: location
    prefix: prefix
    alertEmail: alertEmail
  }
}

// Create the web app, database, network, identities and storage.
module infra 'modules/infrastructure.bicep' = {
  name: 'game-publisher-infrastructure'
  params: {
    location: location
    prefix: prefix
    hostPassword: hostPassword
    appSecret: appSecret
    deploymentProfile: deploymentProfile
    workspaceId: monitoring.outputs.workspaceId
    insightsConnectionString: monitoring.outputs.insightsConnectionString
  }
}

// Enable autoscaling for the Standard plan only.
module autoscale 'modules/autoscale.bicep' = if (deploymentProfile == 'standard') {
  name: 'game-publisher-autoscale'
  params: {
    location: location
    planName: infra.outputs.planName
  }
}

// Enable metric alerts for both profiles, with optional email notifications.
module alerts 'modules/alerts.bicep' = {
  name: 'game-publisher-alerts'
  params: {
    prefix: prefix
    planId: infra.outputs.planId
    webId: infra.outputs.webId
    databaseId: infra.outputs.databaseId
    actionGroupId: monitoring.outputs.actionGroupId
  }
}

// Optional budget alerts that warn about spending but do not stop charges.
module budget 'modules/budget.bicep' = if (monthlyBudget > 0 && !empty(alertEmail)) {
  name: 'game-publisher-budget'
  params: {
    prefix: prefix
    amount: monthlyBudget
    email: alertEmail
    startDate: budgetStartDate
  }
}

// Initialize the database after creating the Azure resources. GitHub Actions handles publishing.
module setup 'modules/setup.bicep' = {
  name: 'game-publisher-setup'
  params: {
    location: location
    deploymentRun: deploymentRun
    setupIdentityName: infra.outputs.setupIdentityName
    setupClientId: infra.outputs.setupClientId
    runtimeClientId: infra.outputs.runtimeClientId
    sqlServerName: infra.outputs.sqlServerName
    sqlServerFqdn: infra.outputs.sqlServerFqdn
    sqlDatabaseName: infra.outputs.sqlDatabaseName
  }
}

// Display non-secret deployment results.
output dashboardUrl string = infra.outputs.dashboardUrl
output databaseInitialized bool = setup.outputs.databaseInitialized
output githubClientId string = infra.outputs.githubClientId
output webAppName string = infra.outputs.webAppName
output sqlServerName string = infra.outputs.sqlServerName
output storageAccountName string = infra.outputs.storageAccountName

output selectedProfile string = deploymentProfile
output logWorkspaceName string = monitoring.outputs.workspaceName
output applicationInsightsName string = monitoring.outputs.insightsName
