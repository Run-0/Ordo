package com.ordo.modules.workspace.event;

/**
 * Published inside workspace transactions when a source is created or updated.
 * Step 5 attaches an @Async @TransactionalEventListener(AFTER_COMMIT) handler
 * to trigger Python RAG chunking/indexing without coupling Step 3 CRUD to Python availability.
 */
public record SourceIndexRequestedEvent(long userId, String sourceId, String action) {
}
