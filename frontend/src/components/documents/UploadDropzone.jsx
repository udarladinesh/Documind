import { FileUp, UploadCloud } from 'lucide-react';
import { useRef, useState } from 'react';
import { uploadDocument } from '../../services/documentService';
import { formatBytes, validatePdfFile } from '../../utils/formatters';
import { AlertBanner } from '../common/AlertBanner';
import { Spinner } from '../common/Spinner';

export function UploadDropzone({ onUploadSuccess, compact = false }) {
  const fileInputRef = useRef(null);
  const [isDragging, setIsDragging] = useState(false);
  const [isUploading, setIsUploading] = useState(false);
  const [progress, setProgress] = useState(0);
  const [selectedFile, setSelectedFile] = useState(null);
  const [error, setError] = useState('');
  const [successMsg, setSuccessMsg] = useState('');

  const handleFile = async (file) => {
    setError('');
    setSuccessMsg('');
    const validationError = validatePdfFile(file);
    if (validationError) {
      setError(validationError);
      return;
    }

    setSelectedFile(file);
    setIsUploading(true);
    setProgress(0);

    try {
      const response = await uploadDocument(file, (pct) => setProgress(pct));
      setSuccessMsg(
        `"${response.document.original_filename}" uploaded and indexed (${response.document.total_pages} pages).`,
      );
      setSelectedFile(null);
      if (fileInputRef.current) {
        fileInputRef.current.value = '';
      }
      if (typeof onUploadSuccess === 'function') {
        onUploadSuccess(response.document);
      }
    } catch (err) {
      setError(err.message || 'Failed to upload PDF.');
    } finally {
      setIsUploading(false);
    }
  };

  const handleDrop = (event) => {
    event.preventDefault();
    setIsDragging(false);
    if (isUploading) return;
    const file = event.dataTransfer.files?.[0];
    if (file) {
      handleFile(file);
    }
  };

  return (
    <div className="space-y-3">
      <div
        onDragOver={(e) => {
          e.preventDefault();
          if (!isUploading) setIsDragging(true);
        }}
        onDragLeave={() => setIsDragging(false)}
        onDrop={handleDrop}
        onClick={() => !isUploading && fileInputRef.current?.click()}
        role="button"
        tabIndex={0}
        onKeyDown={(e) => {
          if ((e.key === 'Enter' || e.key === ' ') && !isUploading) {
            e.preventDefault();
            fileInputRef.current?.click();
          }
        }}
        className={`group cursor-pointer rounded-2xl border-2 border-dashed transition ${
          compact ? 'p-5' : 'p-8'
        } ${
          isDragging
            ? 'border-cyan-400 bg-cyan-500/10'
            : 'border-slate-800 bg-slate-900/50 hover:border-indigo-500/50 hover:bg-slate-900/80'
        } ${isUploading ? 'pointer-events-none opacity-80' : ''}`}
      >
        <input
          ref={fileInputRef}
          type="file"
          accept=".pdf,application/pdf"
          className="hidden"
          onChange={(e) => {
            const file = e.target.files?.[0];
            if (file) handleFile(file);
          }}
        />

        <div className="flex flex-col items-center text-center">
          <div className="mb-3 flex h-12 w-12 items-center justify-center rounded-2xl bg-indigo-500/10 text-indigo-400 transition group-hover:bg-indigo-500/20">
            {isUploading ? <Spinner size="md" /> : <UploadCloud className="h-6 w-6" />}
          </div>

          {isUploading ? (
            <div className="w-full max-w-sm space-y-2">
              <p className="text-sm font-medium text-white">
                {progress < 100
                  ? `Uploading ${selectedFile?.name}... (${progress}%)`
                  : `Processing & embedding ${selectedFile?.name}...`}
              </p>
              <div className="h-2 w-full overflow-hidden rounded-full bg-slate-800">
                <div
                  className="h-full rounded-full bg-gradient-to-r from-indigo-500 to-cyan-400 transition-all duration-300"
                  style={{ width: `${Math.max(progress, 8)}%` }}
                />
              </div>
              <p className="text-xs text-slate-400">
                Extracting pages, generating chunks, and indexing vectors.
              </p>
            </div>
          ) : (
            <>
              <p className="text-sm font-medium text-white">
                Drag and drop your PDF here, or{' '}
                <span className="text-cyan-400 underline decoration-cyan-400/40 underline-offset-2">
                  browse files
                </span>
              </p>
              <p className="mt-1 text-xs text-slate-400">
                PDF files up to 20 MB • Text extraction &amp; semantic indexing
              </p>
              {selectedFile && (
                <div className="mt-2 inline-flex items-center gap-1.5 rounded-lg bg-slate-800 px-2.5 py-1 text-xs text-slate-300">
                  <FileUp className="h-3.5 w-3.5 text-cyan-400" />
                  {selectedFile.name} ({formatBytes(selectedFile.size)})
                </div>
              )}
            </>
          )}
        </div>
      </div>

      <AlertBanner
        variant="error"
        message={error}
        onDismiss={() => setError('')}
      />
      <AlertBanner
        variant="success"
        message={successMsg}
        onDismiss={() => setSuccessMsg('')}
      />
    </div>
  );
}
