import { ArrowUpRight, Check, FileText, Trash2 } from 'lucide-react';
import { Link } from 'react-router-dom';
import { formatBytes, formatDate } from '../../utils/formatters';
import { StatusBadge } from '../common/StatusBadge';

export function DocumentCard({
  document,
  isSelected = false,
  onToggleSelect,
  onDeleteRequest,
}) {
  const isCompleted = document.status === 'COMPLETED';

  return (
    <div
      className={`flex flex-col justify-between rounded-2xl border p-5 transition ${
        isSelected
          ? 'border-cyan-500/50 bg-cyan-500/5'
          : 'border-slate-800/90 bg-slate-900/60 hover:border-slate-700'
      }`}
    >
      <div>
        <div className="flex items-start justify-between gap-3">
          <div className="flex min-w-0 items-start gap-3">
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-indigo-500/10 text-indigo-400">
              <FileText className="h-5 w-5" />
            </div>
            <div className="min-w-0">
              <h3
                className="truncate text-sm font-semibold text-white"
                title={document.original_filename}
              >
                {document.original_filename}
              </h3>
              <p className="mt-0.5 text-xs text-slate-400">
                {formatBytes(document.file_size)} · {formatDate(document.created_at)}
              </p>
            </div>
          </div>

          {typeof onToggleSelect === 'function' && isCompleted && (
            <button
              type="button"
              onClick={() => onToggleSelect(document.id)}
              title="Select for comparison"
              aria-label={`Select ${document.original_filename} for comparison`}
              className={`flex h-6 w-6 shrink-0 items-center justify-center rounded-lg border transition ${
                isSelected
                  ? 'border-cyan-400 bg-cyan-500 text-slate-950'
                  : 'border-slate-700 bg-slate-950 text-transparent hover:border-slate-500'
              }`}
            >
              <Check className="h-3.5 w-3.5" />
            </button>
          )}
        </div>

        <div className="mt-4 flex flex-wrap items-center gap-2">
          <StatusBadge status={document.status} />
          {isCompleted && (
            <>
              <span className="rounded-full border border-slate-800 bg-slate-950/70 px-2.5 py-0.5 text-xs text-slate-300">
                {document.total_pages} {document.total_pages === 1 ? 'page' : 'pages'}
              </span>
              <span className="rounded-full border border-slate-800 bg-slate-950/70 px-2.5 py-0.5 text-xs text-slate-400">
                {document.total_chunks} chunks
              </span>
            </>
          )}
        </div>
      </div>

      <div className="mt-5 flex items-center justify-between gap-2 border-t border-slate-800/80 pt-3.5">
        <Link
          to={`/documents/${document.id}`}
          className="inline-flex items-center gap-1.5 rounded-xl bg-indigo-600/20 px-3 py-1.5 text-xs font-medium text-indigo-300 ring-1 ring-inset ring-indigo-500/30 transition hover:bg-indigo-600/30 hover:text-white"
        >
          Open Workspace
          <ArrowUpRight className="h-3.5 w-3.5" />
        </Link>

        <button
          type="button"
          onClick={() => onDeleteRequest(document)}
          className="inline-flex items-center gap-1 rounded-xl px-2.5 py-1.5 text-xs font-medium text-slate-400 transition hover:bg-rose-500/10 hover:text-rose-300"
          aria-label={`Delete ${document.original_filename}`}
        >
          <Trash2 className="h-3.5 w-3.5" />
          Delete
        </button>
      </div>
    </div>
  );
}
