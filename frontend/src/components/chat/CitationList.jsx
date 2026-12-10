import { ExternalLink, FileText } from 'lucide-react';

export function CitationList({ citations, onSelectCitation, compact = false }) {
  if (!citations || citations.length === 0) {
    return null;
  }

  if (compact) {
    return (
      <div className="mt-2.5 flex flex-wrap gap-1.5">
        {citations.map((cit) => (
          <button
            key={`${cit.document_id}-${cit.chunk_id}`}
            type="button"
            onClick={() => onSelectCitation?.(cit)}
            className="inline-flex items-center gap-1 rounded-lg border border-cyan-500/30 bg-cyan-500/10 px-2.5 py-1 text-[11px] font-medium text-cyan-300 transition hover:bg-cyan-500/20"
            title={cit.snippet}
          >
            <FileText className="h-3 w-3" />
            {cit.source} · p. {cit.page}
          </button>
        ))}
      </div>
    );
  }

  return (
    <div className="space-y-2.5">
      {citations.map((cit, idx) => (
        <div
          key={`${cit.document_id}-${cit.chunk_id}-${idx}`}
          className="rounded-xl border border-slate-800 bg-slate-950/75 p-3.5 transition hover:border-cyan-500/40"
        >
          <div className="flex items-center justify-between gap-2">
            <div className="flex min-w-0 items-center gap-2">
              <FileText className="h-4 w-4 shrink-0 text-cyan-400" />
              <span className="truncate text-xs font-semibold text-white">
                {cit.source}
              </span>
              <span className="shrink-0 rounded-md bg-cyan-500/15 px-2 py-0.5 text-[11px] font-medium text-cyan-300">
                Page {cit.page}
              </span>
            </div>

            {onSelectCitation && (
              <button
                type="button"
                onClick={() => onSelectCitation(cit)}
                className="inline-flex shrink-0 items-center gap-1 rounded-lg bg-slate-900 px-2.5 py-1 text-[11px] font-medium text-indigo-300 ring-1 ring-slate-700 transition hover:bg-indigo-600 hover:text-white"
              >
                View Page
                <ExternalLink className="h-3 w-3" />
              </button>
            )}
          </div>
          {cit.snippet && (
            <p className="mt-2 text-xs leading-relaxed text-slate-400">
              “{cit.snippet}”
            </p>
          )}
        </div>
      ))}
    </div>
  );
}
