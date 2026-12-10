// OPTIONAL SCALING
// Standard can add a second web app instance when CPU usage stays high.
// Scaling back down reduces compute usage when demand falls.

// This module is called only for the Standard (S1) App Service plan.
param location string
param planName string
resource plan 'Microsoft.Web/serverfarms@2023-12-01' existing = {
  name: planName
}
resource scaling 'Microsoft.Insights/autoscaleSettings@2022-10-01' = {
  name: '${planName}-autoscale'
  location: location
  properties: {
    enabled: true
    targetResourceUri: plan.id
    targetResourceLocation: location
    profiles: [
      {
        name: 'CPU-based scaling'
        capacity: {
          minimum: '1'
          maximum: '2'
          default: '1'
        }
        // CPU must stay above 70% for 10 minutes before adding an instance.
        rules: [
          {
            metricTrigger: {
              metricName: 'CpuPercentage'
              metricResourceUri: plan.id
              timeGrain: 'PT1M'
              statistic: 'Average'
              timeWindow: 'PT10M'
              timeAggregation: 'Average'
              operator: 'GreaterThan'
              threshold: 70
            }
            scaleAction: {
              direction: 'Increase'
              type: 'ChangeCount'
              value: '1'
              cooldown: 'PT5M'
            }
          }
          // Reduce capacity after 15 minutes below 30% CPU.
          {
            metricTrigger: {
              metricName: 'CpuPercentage'
              metricResourceUri: plan.id
              timeGrain: 'PT1M'
              statistic: 'Average'
              timeWindow: 'PT15M'
              timeAggregation: 'Average'
              operator: 'LessThan'
              threshold: 30
            }
            scaleAction: {
              direction: 'Decrease'
              type: 'ChangeCount'
              value: '1'
              cooldown: 'PT5M'
            }
          }
        ]
      }
    ]
  }
}
    