import { BookOpenCheck, Download, RefreshCw, Sparkles } from 'lucide-react';
import { useEffect, useState } from 'react';
import {
  exportDocumentSummary,
  getDocumentSummary,
  summarizeDocument,
} from '../../services/documentService';
import { triggerBlobDownload } from '../../utils/formatters';
import { AlertBanner } from '../common/AlertBanner';
import { Spinner } from '../common/Spinner';

export function SummaryPanel({
  documentId,
  isDocumentReady = true,
  onSelectPage,
}) {
  const [summary, setSummary] = useState(null);
  const [isLoading, setIsLoading] = useState(true);
  const [isGenerating, setIsGenerating] = useState(false);
  const [isExporting, setIsExporting] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    let active = true;
    async function loadCached() {
      setIsLoading(true);
      setError('');
      try {
        const data = await getDocumentSummary(documentId);
        if (active) setSummary(data);
      } catch (err) {
        if (!active) return;
        if (err.status === 404) {
          setSummary(null);
        } else {
          setError(err.message || 'Unable to load summary.');
        }
      } finally {
        if (active) setIsLoading(false);
      }
    }
    loadCached();
    return () => {
      active = false;
    };
  }, [documentId]);

  const handleSummarize = async (forceRefresh = false) => {
    setIsGenerating(true);
    setError('');
    try {
      const data = await summarizeDocument(documentId, forceRefresh);
      setSummary(data);
    } catch (err) {
      setError(err.message || 'Failed to generate document summary.');
    } finally {
      setIsGenerating(false);
    }
  };

  const handleExport = async (format) => {
    setIsExporting(true);
    setError('');
    try {
      const { blob, filename } = await exportDocumentSummary(documentId, format);
      triggerBlobDownload(blob, filename || `documind_summary.${format}`);
    } catch (err) {
      setError(err.message || 'Failed to export summary.');
    } finally {
      setIsExporting(false);
    }
  };

  if (isLoading) {
    return (
      <div className="flex h-full items-center justify-center py-12">
        <Spinner size="md" />
      </div>
    );
  }

  return (
    <div className="flex h-full flex-col overflow-y-auto p-4 space-y-4">
      <AlertBanner variant="error" message={error} onDismiss={() => setError('')} />

      {!summary ? (
        <div className="flex flex-col items-center justify-center rounded-2xl border border-dashed border-slate-800 bg-slate-950/60 px-6 py-12 text-center">
          <div className="mb-3 flex h-11 w-11 items-center justify-center rounded-2xl bg-violet-500/15 text-violet-300">
            <BookOpenCheck className="h-5 w-5" />
          </div>
          <h3 className="text-sm font-semibold text-white">No summary generated yet</h3>
          <p className="mt-1 max-w-xs text-xs text-slate-400">
            Generate a full summary, key takeaways, and section breakdown with page
            references.
          </p>
          <button
            type="button"
            disabled={isGenerating || !isDocumentReady}
            onClick={() => handleSummarize(false)}
            className="mt-5 inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-indigo-600 to-violet-600 px-4 py-2 text-xs font-semibold text-white transition hover:from-indigo-500 hover:to-violet-500 disabled:opacity-50"
          >
            {isGenerating ? (
              <>
                <Spinner size="sm" className="text-white" />
                Summarizing...
              </>
            ) : (
              <>
                <Sparkles className="h-4 w-4" />
                Generate Summary
              </>
            )}
          </button>
        </div>
      ) : (
        <>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-xs text-slate-400">
              <span className="rounded-md bg-slate-800 px-2 py-0.5 font-medium text-cyan-300">
                {summary.strategy === 'map_reduce' ? 'Map-Reduce' : 'Single-Pass'}
              </span>
              {summary.cached && (
                <span className="rounded-md bg-indigo-500/15 px-2 py-0.5 text-indigo-300">
                  Cached
                </span>
              )}
            </div>

            <div className="flex flex-wrap items-center gap-1.5">
              <button
                type="button"
                disabled={isGenerating}
                onClick={() => handleSummarize(true)}
                className="inline-flex items-center gap-1 rounded-lg border border-slate-800 bg-slate-950 px-2.5 py-1 text-xs text-slate-200 transition hover:border-indigo-500/40 disabled:opacity-50"
              >
                {isGenerating ? (
                  <Spinner size="sm" />
                ) : (
                  <RefreshCw className="h-3.5 w-3.5" />
                )}
                Refresh
              </button>
              <button
                type="button"
                disabled={isExporting}
                onClick={() => handleExport('pdf')}
                className="inline-flex items-center gap-1 rounded-lg border border-slate-800 bg-slate-950 px-2.5 py-1 text-xs text-slate-200 transition hover:border-cyan-500/40 disabled:opacity-50"
              >
                <Download className="h-3.5 w-3.5" />
                PDF
              </button>
              <button
                type="button"
                disabled={isExporting}
                onClick={() => handleExport('txt')}
                className="inline-flex items-center gap-1 rounded-lg border border-slate-800 bg-slate-950 px-2.5 py-1 text-xs text-slate-200 transition hover:border-indigo-500/40 disabled:opacity-50"
              >
                <Download className="h-3.5 w-3.5" />
                TXT
              </button>
            </div>
          </div>

          <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-4">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-indigo-300">
              Executive Summary
            </h3>
            <p className="mt-2 whitespace-pre-wrap text-sm leading-relaxed text-slate-200">
              {summary.full_summary}
            </p>
          </div>

          {summary.key_points?.length > 0 && (
            <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-4">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-cyan-300">
                Key Points
              </h3>
              <ul className="mt-2.5 space-y-2 text-sm text-slate-200">
                {summary.key_points.map((pt, idx) => (
                  <li key={idx} className="flex items-start gap-2">
                    <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-cyan-400" />
                    <span>{pt}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}

          {summary.section_summaries?.length > 0 && (
            <div className="space-y-2.5">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                Section-Wise Summaries
              </h3>
              {summary.section_summaries.map((sec, idx) => (
                <div
                  key={idx}
                  className="rounded-xl border border-slate-800 bg-slate-950/70 p-4"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <h4 className="text-sm font-semibold text-white">{sec.title}</h4>
                    {sec.pages?.length > 0 && (
                      <div className="flex flex-wrap gap-1">
                        {sec.pages.map((page) => (
                          <button
                            key={page}
                            type="button"
                            onClick={() => onSelectPage?.(page)}
                            className="rounded-md border border-cyan-500/30 bg-cyan-500/10 px-2 py-0.5 text-[11px] font-medium text-cyan-300 transition hover:bg-cyan-500/20"
                          >
                            p. {page}
                          </button>
                        ))}
                      </div>
                    )}
                  </div>
                  <p className="mt-1.5 text-xs leading-relaxed text-slate-300">
                    {sec.summary}
                  </p>
                </div>
              ))}
            </div>
          )}
        </>
      )}
    </div>
  );
}
