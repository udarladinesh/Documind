import { apiBlobRequest, apiRequest, apiUploadWithProgress } from './apiClient';

export function listDocuments() {
  return apiRequest('/documents', { method: 'GET' });
}

export function getDocument(documentId) {
  return apiRequest(`/documents/${documentId}`, { method: 'GET' });
}

export function uploadDocument(file, onProgress) {
  const formData = new FormData();
  formData.append('file', file);
  return apiUploadWithProgress('/documents/upload', formData, onProgress);
}

export function deleteDocument(documentId) {
  return apiRequest(`/documents/${documentId}`, { method: 'DELETE' });
}

export async function fetchDocumentPdfBlob(documentId) {
  const { blob } = await apiBlobRequest(`/documents/${documentId}/file`, {
    method: 'GET',
  });
  return blob;
}

export function summarizeDocument(documentId, forceRefresh = false) {
  return apiRequest(`/documents/${documentId}/summarize`, {
    method: 'POST',
    body: { force_refresh: forceRefresh },
  });
}

export function getDocumentSummary(documentId) {
  return apiRequest(`/documents/${documentId}/summary`, {
    method: 'GET',
  });
}

export function compareDocuments({ documentIds, focusTopic = null }) {
  return apiRequest('/documents/compare', {
    method: 'POST',
    body: {
      document_ids: documentIds,
      focus_topic: focusTopic || null,
    },
  });
}

export function getSuggestedQuestions(documentId, limit = 5) {
  return apiRequest(`/documents/${documentId}/suggested-questions?limit=${limit}`, {
    method: 'GET',
  });
}

export function exportDocumentSummary(documentId, format = 'pdf') {
  return apiBlobRequest(`/documents/${documentId}/export-summary`, {
    method: 'POST',
    body: { format },
  });
}
