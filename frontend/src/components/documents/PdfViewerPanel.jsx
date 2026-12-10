import {
  ChevronLeft,
  ChevronRight,
  FileWarning,
  RotateCcw,
  ZoomIn,
  ZoomOut,
} from 'lucide-react';
import { useEffect, useState } from 'react';
import { Document, Page, pdfjs } from 'react-pdf';
import 'react-pdf/dist/Page/AnnotationLayer.css';
import 'react-pdf/dist/Page/TextLayer.css';
import { fetchDocumentPdfBlob } from '../../services/documentService';
import { Spinner } from '../common/Spinner';

pdfjs.GlobalWorkerOptions.workerSrc = new URL(
  'pdfjs-dist/build/pdf.worker.min.mjs',
  import.meta.url,
).toString();

export function PdfViewerPanel({
  documentId,
  filename,
  currentPage,
  onPageChange,
}) {
  const [pdfUrl, setPdfUrl] = useState(null);
  const [numPages, setNumPages] = useState(0);
  const [scale, setScale] = useState(1.0);
  const [draftPageInput, setDraftPageInput] = useState(null);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState('');

  const displayPageInput = draftPageInput ?? String(currentPage);

  useEffect(() => {
    let active = true;
    let objectUrl = null;

    async function loadPdf() {
      setIsLoading(true);
      setError('');
      setPdfUrl(null);
      setNumPages(0);
      try {
        const blob = await fetchDocumentPdfBlob(documentId);
        if (!active) return;
        objectUrl = URL.createObjectURL(blob);
        setPdfUrl(objectUrl);
      } catch (err) {
        if (!active) return;
        setError(err.message || 'Unable to load the PDF file.');
      } finally {
        if (active) setIsLoading(false);
      }
    }

    loadPdf();

    return () => {
      active = false;
      if (objectUrl) {
        URL.revokeObjectURL(objectUrl);
      }
    };
  }, [documentId]);

  const clampPage = (page) => {
    if (!numPages) return Math.max(1, page);
    return Math.min(Math.max(1, page), numPages);
  };

  const handlePageJump = (event) => {
    event.preventDefault();
    const parsed = Number.parseInt(displayPageInput, 10);
    setDraftPageInput(null);
    if (!Number.isNaN(parsed)) {
      const target = clampPage(parsed);
      onPageChange(target);
    }
  };

  return (
    <div className="flex h-full flex-col overflow-hidden rounded-2xl border border-slate-800/90 bg-slate-900/60">
      {/* Toolbar */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800/80 bg-slate-950/70 px-4 py-2.5">
        <div className="flex items-center gap-1.5">
          <button
            type="button"
            disabled={currentPage <= 1 || !numPages}
            onClick={() => onPageChange(clampPage(currentPage - 1))}
            className="rounded-lg border border-slate-800 bg-slate-900 p-1.5 text-slate-300 transition hover:bg-slate-800 disabled:opacity-40"
            aria-label="Previous page"
          >
            <ChevronLeft className="h-4 w-4" />
          </button>

          <form onSubmit={handlePageJump} className="flex items-center gap-1.5 text-xs">
            <input
              type="text"
              value={displayPageInput}
              onChange={(e) => setDraftPageInput(e.target.value)}
              onBlur={() => setDraftPageInput(null)}
              aria-label="Page number"
              className="w-11 rounded-lg border border-slate-800 bg-slate-900 py-1 text-center font-medium text-white outline-none focus:border-indigo-500"
            />
            <span className="text-slate-400">/ {numPages || '—'}</span>
          </form>

          <button
            type="button"
            disabled={!numPages || currentPage >= numPages}
            onClick={() => onPageChange(clampPage(currentPage + 1))}
            className="rounded-lg border border-slate-800 bg-slate-900 p-1.5 text-slate-300 transition hover:bg-slate-800 disabled:opacity-40"
            aria-label="Next page"
          >
            <ChevronRight className="h-4 w-4" />
          </button>
        </div>

        <span className="hidden max-w-[14rem] truncate text-xs text-slate-400 sm:inline">
          {filename}
        </span>

        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={() => setScale((s) => Math.max(0.6, Number((s - 0.15).toFixed(2))))}
            className="rounded-lg border border-slate-800 bg-slate-900 p-1.5 text-slate-300 transition hover:bg-slate-800"
            aria-label="Zoom out"
          >
            <ZoomOut className="h-4 w-4" />
          </button>
          <span className="w-12 text-center text-xs font-medium text-slate-300">
            {Math.round(scale * 100)}%
          </span>
          <button
            type="button"
            onClick={() => setScale((s) => Math.min(2.2, Number((s + 0.15).toFixed(2))))}
            className="rounded-lg border border-slate-800 bg-slate-900 p-1.5 text-slate-300 transition hover:bg-slate-800"
            aria-label="Zoom in"
          >
            <ZoomIn className="h-4 w-4" />
          </button>
          <button
            type="button"
            onClick={() => setScale(1.0)}
            title="Reset zoom"
            className="rounded-lg border border-slate-800 bg-slate-900 p-1.5 text-slate-400 transition hover:bg-slate-800 hover:text-white"
            aria-label="Reset zoom"
          >
            <RotateCcw className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>

      {/* Viewer Canvas */}
      <div className="flex-1 overflow-auto bg-slate-950/70 p-4">
        {isLoading ? (
          <div className="flex h-full min-h-[24rem] flex-col items-center justify-center text-slate-400">
            <Spinner size="lg" />
            <p className="mt-3 text-xs">Loading PDF document...</p>
          </div>
        ) : error ? (
          <div className="flex h-full min-h-[24rem] flex-col items-center justify-center px-6 text-center">
            <FileWarning className="h-10 w-10 text-rose-400" />
            <p className="mt-3 text-sm font-medium text-white">
              Unable to render PDF
            </p>
            <p className="mt-1 max-w-sm text-xs text-slate-400">{error}</p>
          </div>
        ) : (
          <Document
            file={pdfUrl}
            suspense={false}
            onLoadSuccess={({ numPages: loadedPages }) => {
              setNumPages(loadedPages);
              if (currentPage > loadedPages) {
                onPageChange(1);
              }
            }}
            onLoadError={() => setError('Failed to parse PDF document.')}
            loading={
              <div className="flex min-h-[20rem] items-center justify-center">
                <Spinner size="lg" />
              </div>
            }
          >
            <Page
              pageNumber={clampPage(currentPage)}
              scale={scale}
              suspense={false}
              renderTextLayer
              renderAnnotationLayer
              loading={
                <div className="flex min-h-[20rem] items-center justify-center">
                  <Spinner size="md" />
                </div>
              }
            />
          </Document>
        )}
      </div>
    </div>
  );
}
