import {
  ArrowLeft,
  BookOpenCheck,
  FileText,
  MessageSquare,
  Quote,
} from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { ChatPanel } from '../components/chat/ChatPanel';
import { CitationList } from '../components/chat/CitationList';
import { AlertBanner } from '../components/common/AlertBanner';
import { EmptyState } from '../components/common/EmptyState';
import { Spinner } from '../components/common/Spinner';
import { StatusBadge } from '../components/common/StatusBadge';
import { PdfViewerPanel } from '../components/documents/PdfViewerPanel';
import { SummaryPanel } from '../components/documents/SummaryPanel';
import { getDocument } from '../services/documentService';
import { formatBytes, formatDate } from '../utils/formatters';

export function DocumentWorkspacePage() {
  const { documentId } = useParams();
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();

  const initialPage = Number.parseInt(searchParams.get('page') || '1', 10) || 1;
  const initialConversationId = searchParams.get('conversationId');

  const [document, setDocument] = useState(null);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState('');
  const [pageOverride, setPageOverride] = useState(null);
  const [activeTab, setActiveTab] = useState('chat');
  const [activeCitations, setActiveCitations] = useState([]);

  const currentPage = pageOverride ?? initialPage;
  const setCurrentPage = useCallback((page) => setPageOverride(page), []);

  useEffect(() => {
    let active = true;
    async function loadDocument() {
      setIsLoading(true);
      setError('');
      try {
        const doc = await getDocument(documentId);
        if (active) setDocument(doc);
      } catch (err) {
        if (active) setError(err.message || 'Unable to load document.');
      } finally {
        if (active) setIsLoading(false);
      }
    }
    loadDocument();
    return () => {
      active = false;
    };
  }, [documentId]);

  const handleSelectCitation = useCallback(
    (citation) => {
      const targetPage = Math.max(1, Number(citation.page) || 1);
      if (citation.document_id && citation.document_id !== documentId) {
        navigate(`/documents/${citation.document_id}?page=${targetPage}`);
        return;
      }
      setCurrentPage(targetPage);
    },
    [documentId, navigate, setCurrentPage],
  );

  if (isLoading) {
    return (
      <div className="flex min-h-[28rem] items-center justify-center">
        <Spinner size="lg" />
      </div>
    );
  }

  if (error || !document) {
    return (
      <div className="mx-auto max-w-2xl space-y-4 py-12">
        <AlertBanner
          variant="error"
          message={error || 'Document not found.'}
        />
        <Link
          to="/documents"
          className="inline-flex items-center gap-2 rounded-xl border border-slate-800 bg-slate-900 px-4 py-2 text-sm text-slate-200 hover:bg-slate-800"
        >
          <ArrowLeft className="h-4 w-4" />
          Back to Document Library
        </Link>
      </div>
    );
  }

  const isCompleted = document.status === 'COMPLETED';

  return (
    <div className="mx-auto flex max-w-7xl flex-col gap-4">
      {/* Document Information Header */}
      <div className="flex flex-col justify-between gap-3 rounded-2xl border border-slate-800/90 bg-slate-900/60 px-5 py-4 sm:flex-row sm:items-center">
        <div className="flex min-w-0 items-center gap-3">
          <Link
            to="/documents"
            className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl border border-slate-800 bg-slate-950 text-slate-300 transition hover:border-indigo-500/40 hover:text-white"
            aria-label="Back to documents"
          >
            <ArrowLeft className="h-4 w-4" />
          </Link>
          <div className="min-w-0">
            <h1
              className="truncate text-base font-semibold text-white sm:text-lg"
              title={document.original_filename}
            >
              {document.original_filename}
            </h1>
            <p className="text-xs text-slate-400">
              {formatBytes(document.file_size)} · {document.total_pages} pages ·{' '}
              {document.total_chunks} chunks · Uploaded {formatDate(document.created_at)}
            </p>
          </div>
        </div>

        <StatusBadge status={document.status} />
      </div>

      {!isCompleted && (
        <AlertBanner
          variant="info"
          message={`This document is currently in "${document.status}" status. AI chat and summary tools become available once processing completes.`}
        />
      )}

      {/* Split Workspace */}
      <div className="grid gap-4 lg:h-[calc(100vh-12rem)] lg:grid-cols-12">
        {/* PDF Viewer Panel */}
        <div className="min-h-[32rem] lg:col-span-7 lg:h-full">
          {isCompleted ? (
            <PdfViewerPanel
              key={document.id}
              documentId={document.id}
              filename={document.original_filename}
              currentPage={currentPage}
              onPageChange={setCurrentPage}
            />
          ) : (
            <div className="flex h-full min-h-[24rem] items-center justify-center rounded-2xl border border-slate-800/90 bg-slate-900/60 p-6">
              <EmptyState
                icon={FileText}
                title="PDF preview unavailable"
                description={`Document status is ${document.status}. Only completed documents can be previewed.`}
              />
            </div>
          )}
        </div>

        {/* AI Intelligence Panel */}
        <div className="flex min-h-[34rem] flex-col overflow-hidden rounded-2xl border border-slate-800/90 bg-slate-900/60 lg:col-span-5 lg:h-full">
          {/* Panel Tabs */}
          <div className="grid grid-cols-3 border-b border-slate-800/80 bg-slate-950/70 p-1.5">
            <button
              type="button"
              onClick={() => setActiveTab('chat')}
              className={`inline-flex items-center justify-center gap-1.5 rounded-xl py-2 text-xs font-medium transition ${
                activeTab === 'chat'
                  ? 'bg-indigo-600/20 text-indigo-300 ring-1 ring-inset ring-indigo-500/30'
                  : 'text-slate-400 hover:text-slate-200'
              }`}
            >
              <MessageSquare className="h-3.5 w-3.5" />
              AI Chat
            </button>
            <button
              type="button"
              onClick={() => setActiveTab('summary')}
              className={`inline-flex items-center justify-center gap-1.5 rounded-xl py-2 text-xs font-medium transition ${
                activeTab === 'summary'
                  ? 'bg-indigo-600/20 text-indigo-300 ring-1 ring-inset ring-indigo-500/30'
                  : 'text-slate-400 hover:text-slate-200'
              }`}
            >
              <BookOpenCheck className="h-3.5 w-3.5" />
              Summary
            </button>
            <button
              type="button"
              onClick={() => setActiveTab('citations')}
              className={`inline-flex items-center justify-center gap-1.5 rounded-xl py-2 text-xs font-medium transition ${
                activeTab === 'citations'
                  ? 'bg-indigo-600/20 text-indigo-300 ring-1 ring-inset ring-indigo-500/30'
                  : 'text-slate-400 hover:text-slate-200'
              }`}
            >
              <Quote className="h-3.5 w-3.5" />
              Citations ({activeCitations.length})
            </button>
          </div>

          <div className="min-h-0 flex-1 overflow-hidden">
            <div className={activeTab === 'chat' ? 'h-full' : 'hidden'}>
              <ChatPanel
                key={`${document.id}-${initialConversationId || 'new'}`}
                documentId={document.id}
                initialConversationId={initialConversationId}
                isDocumentReady={isCompleted}
                onSelectCitation={handleSelectCitation}
                onCitationsUpdated={setActiveCitations}
              />
            </div>

            <div className={activeTab === 'summary' ? 'h-full' : 'hidden'}>
              <SummaryPanel
                key={document.id}
                documentId={document.id}
                isDocumentReady={isCompleted}
                onSelectPage={(page) => setCurrentPage(page)}
              />
            </div>

            <div
              className={
                activeTab === 'citations' ? 'h-full overflow-y-auto p-4' : 'hidden'
              }
            >
              {activeCitations.length === 0 ? (
                <EmptyState
                  icon={FileText}
                  title="No active citations yet"
                  description="Ask a question in the AI Chat tab to inspect supporting document snippets and jump to cited pages."
                />
              ) : (
                <CitationList
                  citations={activeCitations}
                  onSelectCitation={handleSelectCitation}
                />
              )}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
