import { apiBlobRequest, apiRequest } from './apiClient';

export function askQuestion({ question, conversationId = null, documentIds = null }) {
  return apiRequest('/chat/ask', {
    method: 'POST',
    body: {
      question,
      conversation_id: conversationId || null,
      document_ids: documentIds && documentIds.length > 0 ? documentIds : null,
    },
  });
}

export function listConversations() {
  return apiRequest('/chat/conversations', { method: 'GET' });
}

export function getConversation(conversationId) {
  return apiRequest(`/chat/conversations/${conversationId}`, { method: 'GET' });
}

export function deleteConversation(conversationId) {
  return apiRequest(`/chat/conversations/${conversationId}`, { method: 'DELETE' });
}

export function exportConversation(conversationId, format = 'pdf') {
  return apiBlobRequest(`/chat/conversations/${conversationId}/export`, {
    method: 'POST',
    body: { format },
  });
}
