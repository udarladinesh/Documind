import {
  Download,
  FileText,
  History,
  MessageSquare,
  Trash2,
} from 'lucide-react';
import { useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { AlertBanner } from '../components/common/AlertBanner';
import { ConfirmModal } from '../components/common/ConfirmModal';
import { EmptyState } from '../components/common/EmptyState';
import { Spinner } from '../components/common/Spinner';
import {
  deleteConversation,
  exportConversation,
  getConversation,
  listConversations,
} from '../services/chatService';
import { formatDateTime, triggerBlobDownload } from '../utils/formatters';

export function HistoryPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const activeId = searchParams.get('conversationId');

  const [conversations, setConversations] = useState([]);
  const [selectedDetail, setSelectedDetail] = useState(null);
  const [isLoadingList, setIsLoadingList] = useState(true);
  const [isLoadingDetail, setIsLoadingDetail] = useState(Boolean(activeId));
  const [isExporting, setIsExporting] = useState(false);
  const [convToDelete, setConvToDelete] = useState(null);
  const [isDeleting, setIsDeleting] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    let active = true;
    listConversations()
      .then((resp) => {
        if (active) setConversations(resp.conversations || []);
      })
      .catch((err) => {
        if (active) setError(err.message || 'Failed to load chat history.');
      })
      .finally(() => {
        if (active) setIsLoadingList(false);
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (!activeId) return undefined;

    let active = true;
    getConversation(activeId)
      .then((detail) => {
        if (active) setSelectedDetail(detail);
      })
      .catch((err) => {
        if (active) setError(err.message || 'Unable to load conversation.');
      })
      .finally(() => {
        if (active) setIsLoadingDetail(false);
      });
    return () => {
      active = false;
    };
  }, [activeId]);

  const handleOpenConversation = (id) => {
    setIsLoadingDetail(true);
    setError('');
    setSearchParams({ conversationId: id });
  };

  const displayedDetail = activeId ? selectedDetail : null;

  const handleConfirmDelete = async () => {
    if (!convToDelete) return;
    setIsDeleting(true);
    try {
      await deleteConversation(convToDelete.id);
      setConversations((prev) => prev.filter((c) => c.id !== convToDelete.id));
      if (activeId === convToDelete.id) {
        setSearchParams({});
        setSelectedDetail(null);
      }
      setConvToDelete(null);
    } catch (err) {
      setError(err.message || 'Failed to delete conversation.');
    } finally {
      setIsDeleting(false);
    }
  };

  const handleExport = async (format) => {
    if (!displayedDetail) return;
    setIsExporting(true);
    setError('');
    try {
      const { blob, filename } = await exportConversation(
        displayedDetail.conversation.id,
        format,
      );
      triggerBlobDownload(
        blob,
        filename || `documind_conversation.${format}`,
      );
    } catch (err) {
      setError(err.message || 'Failed to export conversation.');
    } finally {
      setIsExporting(false);
    }
  };

  return (
    <div className="mx-auto max-w-6xl space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-white">Chat History</h1>
        <p className="mt-1 text-sm text-slate-400">
          Review previous Q&amp;A threads, inspect citations, or export transcripts.
        </p>
      </div>

      <AlertBanner variant="error" message={error} onDismiss={() => setError('')} />

      {isLoadingList ? (
        <div className="flex items-center justify-center py-16">
          <Spinner size="lg" />
        </div>
      ) : conversations.length === 0 ? (
        <EmptyState
          icon={History}
          title="No conversations recorded"
          description="Ask a question inside any document workspace to begin building your history."
          action={
            <Link
              to="/documents"
              className="inline-flex items-center gap-2 rounded-xl bg-indigo-600 px-4 py-2 text-xs font-medium text-white hover:bg-indigo-500"
            >
              Open Documents
            </Link>
          }
        />
      ) : (
        <div className="grid gap-6 lg:grid-cols-12">
          {/* Conversations List */}
          <div className="space-y-2.5 lg:col-span-5">
            {conversations.map((conv) => {
              const isSelected = conv.id === activeId;
              return (
                <div
                  key={conv.id}
                  className={`rounded-2xl border p-4 transition ${
                    isSelected
                      ? 'border-indigo-500/60 bg-indigo-500/10'
                      : 'border-slate-800/90 bg-slate-900/60 hover:border-slate-700'
                  }`}
                >
                  <div className="flex items-start justify-between gap-3">
                    <button
                      type="button"
                      onClick={() => handleOpenConversation(conv.id)}
                      className="min-w-0 flex-1 text-left"
                    >
                      <h3 className="truncate text-sm font-semibold text-white">
                        {conv.title}
                      </h3>
                      <p className="mt-1 text-xs text-slate-400">
                        Created: {formatDateTime(conv.created_at)}
                      </p>
                      <p className="text-xs text-slate-500">
                        Updated: {formatDateTime(conv.updated_at)}
                      </p>
                    </button>
                    <button
                      type="button"
                      onClick={() => setConvToDelete(conv)}
                      className="rounded-lg p-1.5 text-slate-400 transition hover:bg-rose-500/10 hover:text-rose-300"
                      aria-label={`Delete conversation ${conv.title}`}
                    >
                      <Trash2 className="h-4 w-4" />
                    </button>
                  </div>
                </div>
              );
            })}
          </div>

          {/* Conversation Detail */}
          <div className="rounded-2xl border border-slate-800/90 bg-slate-900/60 p-5 lg:col-span-7">
            {isLoadingDetail ? (
              <div className="flex items-center justify-center py-16">
                <Spinner size="lg" />
              </div>
            ) : !displayedDetail ? (
              <EmptyState
                icon={MessageSquare}
                title="Select a conversation"
                description="Choose a conversation on the left to view messages, timestamps, and source citations."
              />
            ) : (
              <div className="space-y-5">
                <div className="flex flex-wrap items-start justify-between gap-3 border-b border-slate-800 pb-4">
                  <div className="min-w-0">
                    <h2 className="truncate text-base font-semibold text-white">
                      {displayedDetail.conversation.title}
                    </h2>
                    <p className="mt-0.5 text-xs text-slate-400">
                      Updated {formatDateTime(displayedDetail.conversation.updated_at)}
                    </p>
                  </div>

                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      disabled={isExporting}
                      onClick={() => handleExport('pdf')}
                      className="inline-flex items-center gap-1.5 rounded-xl border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs font-medium text-slate-200 transition hover:border-cyan-500/40 hover:text-cyan-300 disabled:opacity-50"
                    >
                      <Download className="h-3.5 w-3.5" />
                      PDF
                    </button>
                    <button
                      type="button"
                      disabled={isExporting}
                      onClick={() => handleExport('txt')}
                      className="inline-flex items-center gap-1.5 rounded-xl border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs font-medium text-slate-200 transition hover:border-indigo-500/40 hover:text-indigo-300 disabled:opacity-50"
                    >
                      <Download className="h-3.5 w-3.5" />
                      TXT
                    </button>
                  </div>
                </div>

                <div className="max-h-[34rem] space-y-4 overflow-y-auto pr-1">
                  {displayedDetail.messages.map((msg) => {
                    const isUser = msg.role === 'user';
                    return (
                      <div
                        key={msg.id}
                        className={`rounded-2xl border p-4 ${
                          isUser
                            ? 'ml-6 border-indigo-500/30 bg-indigo-500/10'
                            : 'mr-6 border-slate-800 bg-slate-950/80'
                        }`}
                      >
                        <div className="mb-1.5 flex items-center justify-between text-[11px] text-slate-400">
                          <span className="font-semibold uppercase tracking-wider text-slate-300">
                            {isUser ? 'You' : 'DocuMind AI'}
                          </span>
                          <span>{formatDateTime(msg.created_at)}</span>
                        </div>
                        <p className="whitespace-pre-wrap text-sm leading-relaxed text-slate-100">
                          {msg.content}
                        </p>

                        {msg.citations?.length > 0 && (
                          <div className="mt-3 flex flex-wrap gap-2 border-t border-slate-800/80 pt-2.5">
                            {msg.citations.map((cit) => (
                              <Link
                                key={`${msg.id}-${cit.chunk_id}`}
                                to={`/documents/${cit.document_id}?page=${cit.page}&conversationId=${displayedDetail.conversation.id}`}
                                className="inline-flex items-center gap-1 rounded-lg border border-cyan-500/30 bg-cyan-500/10 px-2.5 py-1 text-xs text-cyan-300 transition hover:bg-cyan-500/20"
                              >
                                <FileText className="h-3 w-3" />
                                {cit.source} · p. {cit.page}
                              </Link>
                            ))}
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              </div>
            )}
          </div>
        </div>
      )}

      <ConfirmModal
        isOpen={Boolean(convToDelete)}
        title="Delete Conversation"
        description={`Delete "${convToDelete?.title}" and all of its messages? This action cannot be undone.`}
        confirmLabel="Delete Conversation"
        isProcessing={isDeleting}
        onConfirm={handleConfirmDelete}
        onCancel={() => !isDeleting && setConvToDelete(null)}
      />
    </div>
  );
}
