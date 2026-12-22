// Storage, database and function app. The workflows are in workflows.bicep,
// because they need the address and the key of the deployed functions.

param location string = resourceGroup().location

@description('The semester that accepts registrations and appears in the report.')
param openSemester string = '2026-FALL'

@description('Lets test files ask for a simulated failure. Must be false in production.')
param allowFailureSimulation bool = true

@secure()
param sqlPassword string

var suffix = uniqueString(resourceGroup().id, location)
var sqlLogin = 'registrationadmin'

// --- Storage: incoming requests, reports, undelivered events, function code

resource storage 'Microsoft.Storage/storageAccounts@2023-05-01' = {
  name: 'streg${suffix}'
  location: location
  sku: { name: 'Standard_LRS' }
  kind: 'StorageV2'
  properties: {
    allowBlobPublicAccess: false
    minimumTlsVersion: 'TLS1_2'
    supportsHttpsTrafficOnly: true
  }

  resource blobs 'blobServices' = {
    name: 'default'

    resource containers 'containers' = [for name in [
      'registrations'
      'reports'
      'undelivered-events'
      'function-code'
    ]: {
      name: name
    }]
  }
}

var storageConnection = 'DefaultEndpointsProtocol=https;AccountName=${storage.name};AccountKey=${storage.listKeys().keys[0].value};EndpointSuffix=${environment().suffixes.storage}'

// --- Database

resource sqlServer 'Microsoft.Sql/servers@2023-08-01' = {
  name: 'sql-registration-${suffix}'
  location: location
  properties: {
    administratorLogin: sqlLogin
    administratorLoginPassword: sqlPassword
    minimalTlsVersion: '1.2'
  }

  // This special rule admits Azure services only: the functions and Cloud Shell
  resource azureServices 'firewallRules' = {
    name: 'AllowAzureServices'
    properties: {
      startIpAddress: '0.0.0.0'
      endIpAddress: '0.0.0.0'
    }
  }

  resource database 'databases' = {
    name: 'registration'
    location: location
    sku: {
      name: 'Basic'
      tier: 'Basic'
      capacity: 5
    }
  }
}

// --- Monitoring

resource logs 'Microsoft.OperationalInsights/workspaces@2023-09-01' = {
  name: 'log-registration-${suffix}'
  location: location
  properties: {
    sku: { name: 'PerGB2018' }
    retentionInDays: 30
  }
}

resource insights 'Microsoft.Insights/components@2020-02-02' = {
  name: 'appi-registration-${suffix}'
  location: location
  kind: 'web'
  properties: {
    Application_Type: 'web'
    WorkspaceResourceId: logs.id
  }
}

// --- Functions

resource plan 'Microsoft.Web/serverfarms@2024-04-01' = {
  name: 'plan-registration-${suffix}'
  location: location
  kind: 'functionapp'
  sku: {
    name: 'FC1'
    tier: 'FlexConsumption'
  }
  properties: {
    reserved: true
  }
}

resource functionApp 'Microsoft.Web/sites@2024-04-01' = {
  name: 'func-registration-${suffix}'
  location: location
  kind: 'functionapp,linux'
  properties: {
    serverFarmId: plan.id
    httpsOnly: true
    functionAppConfig: {
      deployment: {
        storage: {
          type: 'blobContainer'
          value: '${storage.properties.primaryEndpoints.blob}function-code'
          authentication: {
            type: 'StorageAccountConnectionString'
            storageAccountConnectionStringName: 'STORAGE_CONNECTION'
          }
        }
      }
      runtime: {
        name: 'python'
        version: '3.12'
      }
      scaleAndConcurrency: {
        instanceMemoryMB: 512
        maximumInstanceCount: 40
      }
    }
    siteConfig: {
      appSettings: [
        { name: 'AzureWebJobsStorage', value: storageConnection }
        { name: 'APPLICATIONINSIGHTS_CONNECTION_STRING', value: insights.properties.ConnectionString }
        { name: 'STORAGE_CONNECTION', value: storageConnection }
        { name: 'SQL_SERVER', value: sqlServer.properties.fullyQualifiedDomainName }
        { name: 'SQL_DATABASE', value: sqlServer::database.name }
        { name: 'SQL_USER', value: '${sqlLogin}@${sqlServer.name}' }
        { name: 'SQL_PASSWORD', value: sqlPassword }
        { name: 'OPEN_SEMESTER', value: openSemester }
        { name: 'ALLOW_FAILURE_SIMULATION', value: allowFailureSimulation ? 'true' : 'false' }
      ]
    }
  }
  dependsOn: [
    storage::blobs::containers
  ]
}

output functionAppName string = functionApp.name
output storageAccountName string = storage.name
