// METRIC ALERTS
// Each rule watches a metric over a period of time. One resource definition
// is reused for all three rules to avoid repeating the same configuration.

// Use built-in Azure metrics, so alerts work without custom telemetry.
param prefix string
param planId string
param webId string
param databaseId string
param actionGroupId string = ''
var alertRules = [
  {
    name: 'high-cpu'
    resourceId: planId
    namespace: 'Microsoft.Web/serverfarms'
    metric: 'CpuPercentage'
    aggregation: 'Average'
    threshold: 80
    window: 'PT15M'
  }
  {
    name: 'web-errors'
    resourceId: webId
    namespace: 'Microsoft.Web/sites'
    metric: 'Http5xx'
    aggregation: 'Total'
    threshold: 5
    window: 'PT5M'
  }
  {
    name: 'sql-utilization'
    resourceId: databaseId
    namespace: 'Microsoft.Sql/servers/databases'
    metric: 'dtu_consumption_percent'
    aggregation: 'Average'
    threshold: 80
    window: 'PT15M'
  }
]
resource alerts 'Microsoft.Insights/metricAlerts@2018-03-01' = [for rule in alertRules: {
  name: '${prefix}-${rule.name}'
  location: 'global'
  properties: {
    description: 'Monitor ${rule.metric} for the game publisher.'
    severity: 2
    enabled: true
    scopes: [rule.resourceId]
    evaluationFrequency: 'PT5M'
    windowSize: rule.window
    autoMitigate: true
    criteria: {
      'odata.type': 'Microsoft.Azure.Monitor.SingleResourceMultipleMetricCriteria'
      allOf: [
        {
          name: rule.name
          criterionType: 'StaticThresholdCriterion'
          metricNamespace: rule.namespace
          metricName: rule.metric
          timeAggregation: rule.aggregation
          operator: 'GreaterThan'
          threshold: rule.threshold
        }
      ]
    }
    actions: empty(actionGroupId) ? [] : [{ actionGroupId: actionGroupId }]
  }
}]
