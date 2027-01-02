// Shared API helpers for topic planning, work item deletion/restore, and playbook rules CRUD.

export function addPlannedItems(wb, items, options = {}) {
  return wb.writeState('/api/plan', 'POST', { items }, options);
}

export function deleteWorkItem(wb, itemId, options = { editorRefresh: true }) {
  return wb.writeState(`/api/items/${encodeURIComponent(itemId)}`, 'DELETE', {}, options);
}

export function unarchiveWorkItem(wb, itemId, options = { editorRefresh: true }) {
  return wb.writeState(`/api/items/${encodeURIComponent(itemId)}/unarchive`, 'POST', {}, options);
}

export function createPlaybookRule(wb, { rule, evidence = '' }) {
  return wb.writeState('/api/playbook', 'POST', { rule, evidence });
}

export function updatePlaybookRule(wb, ruleId, patch) {
  return wb.writeState(`/api/playbook/${encodeURIComponent(ruleId)}`, 'PATCH', patch);
}

export function deletePlaybookRule(wb, ruleId) {
  return wb.writeState(`/api/playbook/${encodeURIComponent(ruleId)}`, 'DELETE', {});
}
