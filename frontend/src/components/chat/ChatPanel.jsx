import {
  Download,
  FileStack,
  MessageSquarePlus,
  Send,
  Sparkles,
  Trash2,
} from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { usePreferences } from '../../hooks/usePreferences';
import {
  askQuestion,
  deleteConversation,
  exportConversation,
  getConversation,
} from '../../services/chatService';
import {
  getSuggestedQuestions,
  listDocuments,
} from '../../services/documentService';
import { triggerBlobDownload } from '../../utils/formatters';
import { AlertBanner } from '../common/AlertBanner';
import { ConfirmModal } from '../common/ConfirmModal';
import { Spinner } from '../common/Spinner';
import { CitationList } from './CitationList';

export function ChatPanel({
  documentId,
  initialConversationId = null,
  isDocumentReady = true,
  onSelectCitation,
  onCitationsUpdated,
}) {
  const { preferences } = usePreferences();
  const messagesEndRef = useRef(null);

  const [messages, setMessages] = useState([]);
  const [conversationId, setConversationId] = useState(initialConversationId);
  const [question, setQuestion] = useState('');
  const [isSending, setIsSending] = useState(false);
  const [isLoadingConv, setIsLoadingConv] = useState(Boolean(initialConversationId));
  const [error, setError] = useState('');

  // Optional multi-document scope selector
  const [allCompletedDocs, setAllCompletedDocs] = useState([]);
  const [selectedDocIds, setSelectedDocIds] = useState([documentId]);
  const [showDocSelector, setShowDocSelector] = useState(false);

  // Suggested questions
  const [suggestions, setSuggestions] = useState([]);
  const [isLoadingSuggestions, setIsLoadingSuggestions] = useState(
    Boolean(preferences.autoLoadSuggestions && isDocumentReady),
  );

  // Delete / export state
  const [confirmClearOpen, setConfirmClearOpen] = useState(false);
  const [isDeleting, setIsDeleting] = useState(false);
  const [isExporting, setIsExporting] = useState(false);

  useEffect(() => {
    let active = true;
    listDocuments()
      .then((resp) => {
        if (!active) return;
        const completed = (resp.documents || []).filter(
          (doc) => doc.status === 'COMPLETED',
        );
        setAllCompletedDocs(completed);
      })
      .catch(() => {
        // Non-blocking
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (!initialConversationId) return undefined;
    let active = true;
    getConversation(initialConversationId)
      .then((detail) => {
        if (!active) return;
        setConversationId(detail.conversation.id);
        setMessages(detail.messages || []);
        const lastAssistant = [...(detail.messages || [])]
          .reverse()
          .find((m) => m.role === 'assistant');
        if (lastAssistant?.citations && onCitationsUpdated) {
          onCitationsUpdated(lastAssistant.citations);
        }
      })
      .catch((err) => {
        if (active) setError(err.message || 'Unable to load conversation.');
      })
      .finally(() => {
        if (active) setIsLoadingConv(false);
      });
    return () => {
      active = false;
    };
  }, [initialConversationId, onCitationsUpdated]);

  useEffect(() => {
    if (!preferences.autoLoadSuggestions || !isDocumentReady) return undefined;
    let active = true;
    getSuggestedQuestions(documentId, 4)
      .then((resp) => {
        if (active) setSuggestions(resp.questions || []);
      })
      .catch(() => {
        if (active) setSuggestions([]);
      })
      .finally(() => {
        if (active) setIsLoadingSuggestions(false);
      });
    return () => {
      active = false;
    };
  }, [documentId, preferences.autoLoadSuggestions, isDocumentReady]);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages, isSending]);

  const handleLoadSuggestions = async () => {
    setIsLoadingSuggestions(true);
    setError('');
    try {
      const resp = await getSuggestedQuestions(documentId, 4);
      setSuggestions(resp.questions || []);
    } catch (err) {
      setError(err.message || 'Failed to generate suggested questions.');
    } finally {
      setIsLoadingSuggestions(false);
    }
  };

  const toggleDocScope = (id) => {
    setSelectedDocIds((prev) => {
      if (prev.includes(id)) {
        if (prev.length === 1) return prev; // Keep at least 1 selected
        return prev.filter((item) => item !== id);
      }
      return [...prev, id];
    });
  };

  const submitQuestion = async (textToAsk) => {
    const trimmed = textToAsk.trim();
    if (!trimmed || isSending || !isDocumentReady) return;

    setError('');
    setIsSending(true);
    setQuestion('');

    const optimisticUserMsg = {
      id: `temp-user-${Date.now()}`,
      role: 'user',
      content: trimmed,
      citations: [],
    };
    setMessages((prev) => [...prev, optimisticUserMsg]);

    try {
      const resp = await askQuestion({
        question: trimmed,
        conversationId,
        documentIds: selectedDocIds,
      });
      setConversationId(resp.conversation_id);
      const assistantMsg = {
        id: `temp-assistant-${Date.now()}`,
        role: 'assistant',
        content: resp.answer,
        citations: resp.citations || [],
      };
      setMessages((prev) => [...prev, assistantMsg]);
      if (onCitationsUpdated) {
        onCitationsUpdated(resp.citations || []);
      }
    } catch (err) {
      setError(err.message || 'Failed to get an answer from DocuMind.');
      setMessages((prev) => prev.filter((m) => m.id !== optimisticUserMsg.id));
      setQuestion(trimmed);
    } finally {
      setIsSending(false);
    }
  };

  const handleFormSubmit = (event) => {
    event.preventDefault();
    submitQuestion(question);
  };

  const handleStartNewChat = () => {
    setConversationId(null);
    setMessages([]);
    setError('');
    if (onCitationsUpdated) onCitationsUpdated([]);
  };

  const handleDeleteConversation = async () => {
    if (!conversationId) {
      handleStartNewChat();
      setConfirmClearOpen(false);
      return;
    }
    setIsDeleting(true);
    try {
      await deleteConversation(conversationId);
      handleStartNewChat();
      setConfirmClearOpen(false);
    } catch (err) {
      setError(err.message || 'Failed to delete conversation.');
    } finally {
      setIsDeleting(false);
    }
  };

  const handleExportConversation = async (format) => {
    if (!conversationId) return;
    setIsExporting(true);
    setError('');
    try {
      const { blob, filename } = await exportConversation(conversationId, format);
      triggerBlobDownload(blob, filename || `documind_conversation.${format}`);
    } catch (err) {
      setError(err.message || 'Failed to export conversation.');
    } finally {
      setIsExporting(false);
    }
  };

  return (
    <div className="flex h-full flex-col">
      {/* Chat Toolbar */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800/80 px-4 py-2.5">
        <button
          type="button"
          onClick={() => setShowDocSelector((v) => !v)}
          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-800 bg-slate-950 px-2.5 py-1 text-xs font-medium text-slate-300 transition hover:border-indigo-500/40"
        >
          <FileStack className="h-3.5 w-3.5 text-cyan-400" />
          Scope: {selectedDocIds.length}{' '}
          {selectedDocIds.length === 1 ? 'document' : 'documents'}
        </button>

        <div className="flex items-center gap-1.5">
          {conversationId && (
            <>
              <button
                type="button"
                disabled={isExporting}
                onClick={() =>
                  handleExportConversation(preferences.defaultExportFormat || 'pdf')
                }
                title="Export conversation"
                className="inline-flex items-center gap-1 rounded-lg border border-slate-800 bg-slate-950 px-2.5 py-1 text-xs text-slate-300 transition hover:border-cyan-500/40 disabled:opacity-50"
              >
                <Download className="h-3.5 w-3.5" />
                Export
              </button>
              <button
                type="button"
                onClick={() => setConfirmClearOpen(true)}
                title="Delete conversation"
                className="rounded-lg border border-slate-800 bg-slate-950 p-1.5 text-slate-400 transition hover:border-rose-500/40 hover:text-rose-300"
                aria-label="Delete conversation"
              >
                <Trash2 className="h-3.5 w-3.5" />
              </button>
            </>
          )}
          <button
            type="button"
            onClick={handleStartNewChat}
            title="New conversation"
            className="inline-flex items-center gap-1 rounded-lg border border-slate-800 bg-slate-950 px-2.5 py-1 text-xs text-slate-300 transition hover:border-indigo-500/40"
          >
            <MessageSquarePlus className="h-3.5 w-3.5" />
            New
          </button>
        </div>
      </div>

      {/* Multi-doc scope selector */}
      {showDocSelector && allCompletedDocs.length > 0 && (
        <div className="border-b border-slate-800/80 bg-slate-950/80 px-4 py-3">
          <p className="mb-2 text-[11px] font-medium uppercase tracking-wider text-slate-400">
            Query across selected documents
          </p>
          <div className="flex flex-wrap gap-1.5">
            {allCompletedDocs.map((doc) => {
              const active = selectedDocIds.includes(doc.id);
              return (
                <button
                  key={doc.id}
                  type="button"
                  onClick={() => toggleDocScope(doc.id)}
                  className={`max-w-[14rem] truncate rounded-lg border px-2.5 py-1 text-xs transition ${
                    active
                      ? 'border-cyan-500/50 bg-cyan-500/15 text-cyan-200'
                      : 'border-slate-800 bg-slate-900 text-slate-400 hover:border-slate-700'
                  }`}
                >
                  {doc.original_filename}
                </button>
              );
            })}
          </div>
        </div>
      )}

      <AlertBanner
        variant="error"
        message={error}
        onDismiss={() => setError('')}
        className="mx-4 mt-3"
      />

      {/* Message Feed */}
      <div className="flex-1 space-y-4 overflow-y-auto p-4">
        {isLoadingConv ? (
          <div className="flex justify-center py-12">
            <Spinner size="md" />
          </div>
        ) : messages.length === 0 ? (
          <div className="space-y-4 py-4">
            <div className="rounded-2xl border border-slate-800/80 bg-slate-950/60 p-4 text-center">
              <Sparkles className="mx-auto h-6 w-6 text-cyan-400" />
              <p className="mt-2 text-sm font-medium text-white">
                Ask anything about this document
              </p>
              <p className="mt-1 text-xs text-slate-400">
                Answers are grounded in retrieved chunks with clickable page
                citations.
              </p>
            </div>

            {/* Suggested Questions */}
            <div className="space-y-2">
              <div className="flex items-center justify-between">
                <span className="text-xs font-medium text-slate-400">
                  Suggested Questions
                </span>
                <button
                  type="button"
                  onClick={handleLoadSuggestions}
                  disabled={isLoadingSuggestions}
                  className="text-xs font-medium text-cyan-400 hover:text-cyan-300 disabled:opacity-50"
                >
                  {isLoadingSuggestions ? 'Generating...' : 'Refresh'}
                </button>
              </div>

              {isLoadingSuggestions ? (
                <div className="flex items-center gap-2 text-xs text-slate-400">
                  <Spinner size="sm" />
                  Generating questions from document content...
                </div>
              ) : (
                <div className="flex flex-col gap-2">
                  {suggestions.map((q, idx) => (
                    <button
                      key={idx}
                      type="button"
                      onClick={() => submitQuestion(q)}
                      className="rounded-xl border border-slate-800 bg-slate-950/70 px-3.5 py-2.5 text-left text-xs text-slate-200 transition hover:border-indigo-500/40 hover:bg-indigo-500/10"
                    >
                      {q}
                    </button>
                  ))}
                </div>
              )}
            </div>
          </div>
        ) : (
          messages.map((msg) => {
            const isUser = msg.role === 'user';
            return (
              <div
                key={msg.id}
                className={`flex ${isUser ? 'justify-end' : 'justify-start'}`}
              >
                <div
                  className={`max-w-[90%] rounded-2xl px-4 py-3 text-sm leading-relaxed ${
                    isUser
                      ? 'bg-gradient-to-br from-indigo-600 to-violet-600 text-white'
                      : 'border border-slate-800 bg-slate-950/90 text-slate-100'
                  }`}
                >
                  <p className="whitespace-pre-wrap">{msg.content}</p>
                  {!isUser && msg.citations?.length > 0 && (
                    <CitationList
                      citations={msg.citations}
                      onSelectCitation={onSelectCitation}
                      compact
                    />
                  )}
                </div>
              </div>
            );
          })
        )}

        {isSending && (
          <div className="flex justify-start">
            <div className="inline-flex items-center gap-2 rounded-2xl border border-slate-800 bg-slate-950/90 px-4 py-3 text-xs text-slate-300">
              <Spinner size="sm" />
              Searching document chunks and generating answer...
            </div>
          </div>
        )}
        <div ref={messagesEndRef} />
      </div>

      {/* Question Input */}
      <form
        onSubmit={handleFormSubmit}
        className="border-t border-slate-800/80 bg-slate-950/70 p-3"
      >
        <div className="flex items-end gap-2">
          <textarea
            rows={2}
            disabled={!isDocumentReady}
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey) {
                e.preventDefault();
                submitQuestion(question);
              }
            }}
            placeholder={
              isDocumentReady
                ? 'Ask a question or follow-up...'
                : 'Chat unavailable until document processing completes.'
            }
            className="flex-1 resize-none rounded-xl border border-slate-800 bg-slate-900 px-3.5 py-2.5 text-sm text-white placeholder-slate-500 outline-none transition focus:border-indigo-500 disabled:opacity-50"
          />
          <button
            type="submit"
            disabled={!question.trim() || isSending || !isDocumentReady}
            className="inline-flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-indigo-600 text-white transition hover:bg-indigo-500 disabled:opacity-40"
            aria-label="Send question"
          >
            <Send className="h-4 w-4" />
          </button>
        </div>
      </form>

      <ConfirmModal
        isOpen={confirmClearOpen}
        title="Delete Conversation"
        description="Delete this conversation history permanently?"
        confirmLabel="Delete"
        isProcessing={isDeleting}
        onConfirm={handleDeleteConversation}
        onCancel={() => !isDeleting && setConfirmClearOpen(false)}
      />
    </div>
  );
}
