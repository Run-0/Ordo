// Shared API helpers for AI provider configuration CRUD and model sync.

export function saveConnectionProvider(wb, payload) {
  return wb.request('/api/connection/provider', {
    method: 'POST',
    body: payload,
  });
}

export function mutateConnectionProvider(wb, { id, action }) {
  return wb.request('/api/connection/provider/delete', {
    method: 'POST',
    body: { id, action },
  });
}

export function syncConnectionProviderModels(requestFn, providerId) {
  return requestFn('/api/connection/provider/sync', {
    method: 'POST',
    body: { providerId },
  });
}
