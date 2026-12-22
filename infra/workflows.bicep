// The two workflows, and the Event Grid subscription that starts the first one.

param location string = resourceGroup().location
param functionAppName string
param storageAccountName string

@description('The semester of the scheduled report.')
param openSemester string = '2026-FALL'

@allowed(['Enabled', 'Disabled'])
param reportState string = 'Enabled'

resource functionApp 'Microsoft.Web/sites@2024-04-01' existing = {
  name: functionAppName
}

resource storage 'Microsoft.Storage/storageAccounts@2023-05-01' existing = {
  name: storageAccountName
}

var functionsUrl = 'https://${functionApp.properties.defaultHostName}/api'
var functionKey = listKeys('${functionApp.id}/host/default', '2024-04-01').functionKeys.default

resource registration 'Microsoft.Logic/workflows@2019-05-01' = {
  name: 'registration-workflow'
  location: location
  properties: {
    definition: loadJsonContent('../workflows/registration.json')
    parameters: {
      functionsUrl: { value: functionsUrl }
      functionKey: { value: functionKey }
    }
  }
}

resource reporting 'Microsoft.Logic/workflows@2019-05-01' = {
  name: 'reporting-workflow'
  location: location
  properties: {
    state: reportState
    definition: loadJsonContent('../workflows/reporting.json')
    parameters: {
      functionsUrl: { value: functionsUrl }
      functionKey: { value: functionKey }
      semester: { value: openSemester }
    }
  }
}

// Only new .json files in the registrations container start the workflow.
// Reports go to another container, so they can never start a registration.
resource registrationUploaded 'Microsoft.EventGrid/eventSubscriptions@2022-06-15' = {
  name: 'registration-uploaded'
  scope: storage
  properties: {
    destination: {
      endpointType: 'WebHook'
      properties: {
        endpointUrl: listCallbackUrl('${registration.id}/triggers/When_file_is_uploaded', '2019-05-01').value
      }
    }
    filter: {
      includedEventTypes: ['Microsoft.Storage.BlobCreated']
      subjectBeginsWith: '/blobServices/default/containers/registrations/blobs/'
      subjectEndsWith: '.json'
    }
    retryPolicy: {
      maxDeliveryAttempts: 30
      eventTimeToLiveInMinutes: 1440
    }
    deadLetterDestination: {
      endpointType: 'StorageBlob'
      properties: {
        resourceId: storage.id
        blobContainerName: 'undelivered-events'
      }
    }
  }
}
