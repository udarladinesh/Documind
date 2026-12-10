import {
  ArrowRight,
  FileText,
  GitCompare,
  MessageSquare,
  Sparkles,
  Upload,
} from 'lucide-react';
import { useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { AlertBanner } from '../components/common/AlertBanner';
import { EmptyState } from '../components/common/EmptyState';
import { Spinner } from '../components/common/Spinner';
import { StatusBadge } from '../components/common/StatusBadge';
import { StatCard } from '../components/dashboard/StatCard';
import { useAuth } from '../hooks/useAuth';
import { listConversations } from '../services/chatService';
import { listDocuments } from '../services/documentService';
import { formatBytes, formatDate, formatDateTime } from '../utils/formatters';

export function DashboardPage() {
  const { user } = useAuth();
  const navigate = useNavigate();

  const [documents, setDocuments] = useState([]);
  const [conversations, setConversations] = useState([]);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState('');

  useEffect(() => {
    let active = true;
    async function loadDashboard() {
      setIsLoading(true);
      setError('');
      try {
        const [docsResp, convsResp] = await Promise.all([
          listDocuments(),
          listConversations(),
        ]);
        if (!active) return;
        setDocuments(docsResp.documents || []);
        setConversations(convsResp.conversations || []);
      } catch (err) {
        if (!active) return;
        setError(err.message || 'Failed to load dashboard data.');
      } finally {
        if (active) setIsLoading(false);
      }
    }
    loadDashboard();
    return () => {
      active = false;
    };
  }, []);

  const completedDocs = documents.filter((doc) => doc.status === 'COMPLETED');
  const recentDocs = documents.slice(0, 5);
  const recentConversations = conversations.slice(0, 5);

  const handleQuickChat = () => {
    if (completedDocs.length > 0) {
      navigate(`/documents/${completedDocs[0].id}`);
    } else {
      navigate('/documents');
    }
  };

  return (
    <div className="mx-auto max-w-6xl space-y-6">
      {/* Header & Quick Actions */}
      <div className="flex flex-col justify-between gap-4 rounded-2xl border border-slate-800/90 bg-gradient-to-br from-slate-900/90 via-slate-900/70 to-indigo-950/40 p-6 sm:flex-row sm:items-center">
        <div>
          <p className="text-xs font-medium uppercase tracking-wider text-cyan-400">
            Workspace Overview
          </p>
          <h1 className="mt-1 text-2xl font-bold text-white">
            Welcome back, {user?.name || 'there'}
          </h1>
          <p className="mt-1 text-sm text-slate-400">
            Upload PDFs, inspect AI summaries, and verify grounded answers.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <Link
            to="/documents"
            className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-indigo-600 to-violet-600 px-4 py-2.5 text-sm font-medium text-white shadow-lg shadow-indigo-500/20 transition hover:from-indigo-500 hover:to-violet-500"
          >
            <Upload className="h-4 w-4" />
            Upload PDF
          </Link>
          <button
            type="button"
            onClick={handleQuickChat}
            className="inline-flex items-center gap-2 rounded-xl border border-slate-700 bg-slate-900 px-4 py-2.5 text-sm font-medium text-slate-200 transition hover:border-cyan-500/40 hover:bg-slate-800"
          >
            <MessageSquare className="h-4 w-4 text-cyan-400" />
            Start Chat
          </button>
        </div>
      </div>

      <AlertBanner variant="error" message={error} onDismiss={() => setError('')} />

      {/* Stats */}
      <div className="grid gap-4 sm:grid-cols-3">
        <StatCard
          icon={FileText}
          label="Total Uploaded Documents"
          value={isLoading ? '—' : documents.length}
          subtitle={`${completedDocs.length} ready for AI analysis`}
          accent="indigo"
        />
        <StatCard
          icon={MessageSquare}
          label="Conversations"
          value={isLoading ? '—' : conversations.length}
          subtitle="Saved Q&A threads with citations"
          accent="cyan"
        />
        <StatCard
          icon={GitCompare}
          label="Compare Documents"
          value={completedDocs.length >= 2 ? 'Ready' : 'Need 2+'}
          subtitle="Cross-check policies & reports"
          accent="violet"
        />
      </div>

      {isLoading ? (
        <div className="flex items-center justify-center py-16">
          <Spinner size="lg" />
        </div>
      ) : (
        <div className="grid gap-6 lg:grid-cols-2">
          {/* Recent Documents */}
          <section className="rounded-2xl border border-slate-800/90 bg-slate-900/50 p-5">
            <div className="mb-4 flex items-center justify-between">
              <h2 className="text-base font-semibold text-white">Recent Documents</h2>
              <Link
                to="/documents"
                className="inline-flex items-center gap-1 text-xs font-medium text-cyan-400 hover:text-cyan-300"
              >
                View all
                <ArrowRight className="h-3.5 w-3.5" />
              </Link>
            </div>

            {recentDocs.length === 0 ? (
              <EmptyState
                icon={FileText}
                title="No documents yet"
                description="Upload your first PDF to start asking questions and generating summaries."
                action={
                  <Link
                    to="/documents"
                    className="inline-flex items-center gap-2 rounded-xl bg-indigo-600 px-4 py-2 text-xs font-medium text-white hover:bg-indigo-500"
                  >
                    <Upload className="h-3.5 w-3.5" />
                    Upload PDF
                  </Link>
                }
              />
            ) : (
              <div className="space-y-2.5">
                {recentDocs.map((doc) => (
                  <Link
                    key={doc.id}
                    to={`/documents/${doc.id}`}
                    className="flex items-center justify-between gap-3 rounded-xl border border-slate-800/80 bg-slate-950/60 px-4 py-3 transition hover:border-indigo-500/40 hover:bg-slate-950"
                  >
                    <div className="min-w-0">
                      <p className="truncate text-sm font-medium text-slate-100">
                        {doc.original_filename}
                      </p>
                      <p className="mt-0.5 text-xs text-slate-400">
                        {formatBytes(doc.file_size)} · {doc.total_pages} pages ·{' '}
                        {formatDate(doc.created_at)}
                      </p>
                    </div>
                    <StatusBadge status={doc.status} />
                  </Link>
                ))}
              </div>
            )}
          </section>

          {/* Recent Conversations */}
          <section className="rounded-2xl border border-slate-800/90 bg-slate-900/50 p-5">
            <div className="mb-4 flex items-center justify-between">
              <h2 className="text-base font-semibold text-white">
                Recent Conversations
              </h2>
              <Link
                to="/history"
                className="inline-flex items-center gap-1 text-xs font-medium text-cyan-400 hover:text-cyan-300"
              >
                View history
                <ArrowRight className="h-3.5 w-3.5" />
              </Link>
            </div>

            {recentConversations.length === 0 ? (
              <EmptyState
                icon={Sparkles}
                title="No conversations yet"
                description="Open any uploaded PDF in the workspace and ask your first question."
                action={
                  <button
                    type="button"
                    onClick={handleQuickChat}
                    className="inline-flex items-center gap-2 rounded-xl bg-cyan-500 px-4 py-2 text-xs font-semibold text-slate-950 hover:bg-cyan-400"
                  >
                    <MessageSquare className="h-3.5 w-3.5" />
                    Start Chatting
                  </button>
                }
              />
            ) : (
              <div className="space-y-2.5">
                {recentConversations.map((conv) => (
                  <Link
                    key={conv.id}
                    to={`/history?conversationId=${conv.id}`}
                    className="flex items-center justify-between gap-3 rounded-xl border border-slate-800/80 bg-slate-950/60 px-4 py-3 transition hover:border-cyan-500/40 hover:bg-slate-950"
                  >
                    <div className="min-w-0">
                      <p className="truncate text-sm font-medium text-slate-100">
                        {conv.title}
                      </p>
                      <p className="mt-0.5 text-xs text-slate-400">
                        Updated {formatDateTime(conv.updated_at)}
                      </p>
                    </div>
                    <ArrowRight className="h-4 w-4 shrink-0 text-slate-500" />
                  </Link>
                ))}
              </div>
            )}
          </section>
        </div>
      )}
    </div>
  );
}
