import {
  AlertTriangle,
  Check,
  FileText,
  GitCompare,
  Info,
  Layers,
  Scale,
} from 'lucide-react';
import { useEffect, useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { AlertBanner } from '../components/common/AlertBanner';
import { EmptyState } from '../components/common/EmptyState';
import { Spinner } from '../components/common/Spinner';
import { compareDocuments, listDocuments } from '../services/documentService';

function FindingSection({ title, icon: Icon, findings, accentClass }) {
  return (
    <section className="rounded-2xl border border-slate-800/90 bg-slate-900/60 p-5">
      <div className="mb-4 flex items-center gap-2.5">
        <div className={`flex h-8 w-8 items-center justify-center rounded-xl ${accentClass}`}>
          <Icon className="h-4 w-4" />
        </div>
        <h2 className="text-base font-semibold text-white">{title}</h2>
      </div>

      {findings.length === 0 ? (
        <p className="text-sm text-slate-400">None identified from retrieved excerpts.</p>
      ) : (
        <div className="space-y-3">
          {findings.map((finding, idx) => (
            <div
              key={`${finding.title}-${idx}`}
              className="rounded-xl border border-slate-800 bg-slate-950/70 p-4"
            >
              <h3 className="text-sm font-semibold text-white">{finding.title}</h3>
              <p className="mt-1.5 text-sm leading-relaxed text-slate-300">
                {finding.details}
              </p>
              {finding.citations?.length > 0 && (
                <div className="mt-3 flex flex-wrap gap-2">
                  {finding.citations.map((cit) => (
                    <Link
                      key={`${cit.document_id}-${cit.chunk_id}`}
                      to={`/documents/${cit.document_id}?page=${cit.page}`}
                      className="inline-flex items-center gap-1 rounded-lg border border-cyan-500/30 bg-cyan-500/10 px-2.5 py-1 text-xs text-cyan-300 transition hover:bg-cyan-500/20"
                    >
                      <FileText className="h-3 w-3" />
                      {cit.source} · p. {cit.page}
                    </Link>
                  ))}
                </div>
              )}
            </div>
          ))}
        </div>
      )}
    </section>
  );
}

export function ComparePage() {
  const location = useLocation();
  const initialSelected = location.state?.selectedIds || [];

  const [documents, setDocuments] = useState([]);
  const [selectedIds, setSelectedIds] = useState(initialSelected);
  const [focusTopic, setFocusTopic] = useState('');
  const [result, setResult] = useState(null);
  const [isLoadingDocs, setIsLoadingDocs] = useState(true);
  const [isComparing, setIsComparing] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    let active = true;
    async function fetchDocs() {
      setIsLoadingDocs(true);
      try {
        const resp = await listDocuments();
        if (!active) return;
        const completed = (resp.documents || []).filter(
          (doc) => doc.status === 'COMPLETED',
        );
        setDocuments(completed);
      } catch (err) {
        if (!active) return;
        setError(err.message || 'Failed to load documents.');
      } finally {
        if (active) setIsLoadingDocs(false);
      }
    }
    fetchDocs();
    return () => {
      active = false;
    };
  }, []);

  const toggleDoc = (docId) => {
    setError('');
    setSelectedIds((prev) => {
      if (prev.includes(docId)) {
        return prev.filter((id) => id !== docId);
      }
      if (prev.length >= 5) {
        setError('You can compare at most 5 documents at once.');
        return prev;
      }
      return [...prev, docId];
    });
  };

  const handleCompare = async (event) => {
    event.preventDefault();
    setError('');
    if (selectedIds.length < 2) {
      setError('Select at least 2 completed documents to compare.');
      return;
    }

    setIsComparing(true);
    try {
      const response = await compareDocuments({
        documentIds: selectedIds,
        focusTopic: focusTopic.trim() || null,
      });
      setResult(response);
    } catch (err) {
      setError(err.message || 'Document comparison failed.');
    } finally {
      setIsComparing(false);
    }
  };

  return (
    <div className="mx-auto max-w-6xl space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-white">Document Comparison</h1>
        <p className="mt-1 text-sm text-slate-400">
          Select 2 to 5 documents to uncover common themes, differences, and
          conflicting statements with source citations.
        </p>
      </div>

      <AlertBanner variant="error" message={error} onDismiss={() => setError('')} />

      {isLoadingDocs ? (
        <div className="flex items-center justify-center py-16">
          <Spinner size="lg" />
        </div>
      ) : documents.length < 2 ? (
        <EmptyState
          icon={GitCompare}
          title="At least 2 processed documents required"
          description="Upload at least two PDF documents to compare their contents side-by-side."
          action={
            <Link
              to="/documents"
              className="inline-flex items-center gap-2 rounded-xl bg-indigo-600 px-4 py-2 text-xs font-medium text-white hover:bg-indigo-500"
            >
              Go to Document Library
            </Link>
          }
        />
      ) : (
        <form
          onSubmit={handleCompare}
          className="space-y-4 rounded-2xl border border-slate-800/90 bg-slate-900/60 p-5"
        >
          <div className="flex items-center justify-between">
            <span className="text-xs font-medium uppercase tracking-wider text-slate-400">
              Select Documents ({selectedIds.length}/5 selected)
            </span>
          </div>

          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {documents.map((doc) => {
              const selected = selectedIds.includes(doc.id);
              return (
                <button
                  key={doc.id}
                  type="button"
                  onClick={() => toggleDoc(doc.id)}
                  className={`flex items-center justify-between gap-3 rounded-xl border px-3.5 py-3 text-left transition ${
                    selected
                      ? 'border-cyan-400/60 bg-cyan-500/10 text-white'
                      : 'border-slate-800 bg-slate-950/60 text-slate-300 hover:border-slate-700'
                  }`}
                >
                  <div className="min-w-0">
                    <p className="truncate text-sm font-medium">
                      {doc.original_filename}
                    </p>
                    <p className="text-xs text-slate-400">{doc.total_pages} pages</p>
                  </div>
                  <div
                    className={`flex h-5 w-5 shrink-0 items-center justify-center rounded-md border ${
                      selected
                        ? 'border-cyan-400 bg-cyan-500 text-slate-950'
                        : 'border-slate-700 bg-slate-900 text-transparent'
                    }`}
                  >
                    <Check className="h-3.5 w-3.5" />
                  </div>
                </button>
              );
            })}
          </div>

          <div className="flex flex-col gap-3 pt-2 sm:flex-row">
            <input
              type="text"
              value={focusTopic}
              onChange={(e) => setFocusTopic(e.target.value)}
              placeholder="Optional focus topic (e.g. remote work policy, SLA limits, budget)..."
              className="flex-1 rounded-xl border border-slate-800 bg-slate-950 px-4 py-2.5 text-sm text-white placeholder-slate-500 outline-none transition focus:border-indigo-500"
            />
            <button
              type="submit"
              disabled={isComparing || selectedIds.length < 2}
              className="inline-flex items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-indigo-600 to-violet-600 px-5 py-2.5 text-sm font-semibold text-white transition hover:from-indigo-500 hover:to-violet-500 disabled:opacity-50"
            >
              {isComparing ? (
                <>
                  <Spinner size="sm" className="text-white" />
                  Comparing...
                </>
              ) : (
                <>
                  <GitCompare className="h-4 w-4" />
                  Compare Documents
                </>
              )}
            </button>
          </div>
        </form>
      )}

      {result && (
        <div className="space-y-5">
          <div className="rounded-2xl border border-indigo-500/30 bg-indigo-500/10 p-5">
            <h2 className="text-sm font-semibold uppercase tracking-wider text-indigo-300">
              Comparison Overview
            </h2>
            <p className="mt-2 text-sm leading-relaxed text-slate-100">
              {result.summary}
            </p>
          </div>

          <div className="grid gap-5 lg:grid-cols-2">
            <FindingSection
              title="Common Topics"
              icon={Layers}
              findings={result.common_topics}
              accentClass="bg-cyan-500/15 text-cyan-300"
            />
            <FindingSection
              title="Key Differences"
              icon={Scale}
              findings={result.key_differences}
              accentClass="bg-indigo-500/15 text-indigo-300"
            />
          </div>

          <FindingSection
            title="Conflicting Statements"
            icon={AlertTriangle}
            findings={result.conflicting_statements}
            accentClass="bg-rose-500/15 text-rose-300"
          />

          {result.insufficient_evidence_notes?.length > 0 && (
            <section className="rounded-2xl border border-amber-500/30 bg-amber-500/10 p-5">
              <div className="mb-2 flex items-center gap-2 text-amber-300">
                <Info className="h-4 w-4" />
                <h2 className="text-sm font-semibold">Insufficient Evidence Notes</h2>
              </div>
              <ul className="list-disc space-y-1 pl-5 text-sm text-amber-100/90">
                {result.insufficient_evidence_notes.map((note, idx) => (
                  <li key={idx}>{note}</li>
                ))}
              </ul>
            </section>
          )}
        </div>
      )}
    </div>
  );
}
