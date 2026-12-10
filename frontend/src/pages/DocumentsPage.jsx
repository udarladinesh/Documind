import { FileText, GitCompare, Search } from 'lucide-react';
import { useEffect, useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { AlertBanner } from '../components/common/AlertBanner';
import { ConfirmModal } from '../components/common/ConfirmModal';
import { EmptyState } from '../components/common/EmptyState';
import { Spinner } from '../components/common/Spinner';
import { DocumentCard } from '../components/documents/DocumentCard';
import { UploadDropzone } from '../components/documents/UploadDropzone';
import { deleteDocument, listDocuments } from '../services/documentService';

export function DocumentsPage() {
  const navigate = useNavigate();

  const [documents, setDocuments] = useState([]);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState('');
  const [searchQuery, setSearchQuery] = useState('');
  const [selectedIds, setSelectedIds] = useState([]);
  const [docToDelete, setDocToDelete] = useState(null);
  const [isDeleting, setIsDeleting] = useState(false);

  useEffect(() => {
    let active = true;
    listDocuments()
      .then((response) => {
        if (active) setDocuments(response.documents || []);
      })
      .catch((err) => {
        if (active) setError(err.message || 'Failed to load documents.');
      })
      .finally(() => {
        if (active) setIsLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  const filteredDocuments = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    if (!q) return documents;
    return documents.filter((doc) =>
      doc.original_filename.toLowerCase().includes(q),
    );
  }, [documents, searchQuery]);

  const toggleSelect = (docId) => {
    setSelectedIds((prev) =>
      prev.includes(docId) ? prev.filter((id) => id !== docId) : [...prev, docId],
    );
  };

  const handleConfirmDelete = async () => {
    if (!docToDelete) return;
    setIsDeleting(true);
    setError('');
    try {
      await deleteDocument(docToDelete.id);
      setDocuments((prev) => prev.filter((d) => d.id !== docToDelete.id));
      setSelectedIds((prev) => prev.filter((id) => id !== docToDelete.id));
      setDocToDelete(null);
    } catch (err) {
      setError(err.message || 'Failed to delete document.');
    } finally {
      setIsDeleting(false);
    }
  };

  const handleCompareSelected = () => {
    navigate('/compare', { state: { selectedIds } });
  };

  return (
    <div className="mx-auto max-w-6xl space-y-6">
      <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
        <div>
          <h1 className="text-2xl font-bold text-white">Document Library</h1>
          <p className="mt-1 text-sm text-slate-400">
            Upload PDFs, open the AI workspace, or select 2+ files to compare.
          </p>
        </div>

        {selectedIds.length >= 2 && (
          <button
            type="button"
            onClick={handleCompareSelected}
            className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-violet-600 to-cyan-600 px-4 py-2.5 text-sm font-semibold text-white shadow-lg transition hover:from-violet-500 hover:to-cyan-500"
          >
            <GitCompare className="h-4 w-4" />
            Compare Selected ({selectedIds.length})
          </button>
        )}
      </div>

      <UploadDropzone
        onUploadSuccess={(newDoc) =>
          setDocuments((prev) => [newDoc, ...prev.filter((d) => d.id !== newDoc.id)])
        }
      />

      <AlertBanner variant="error" message={error} onDismiss={() => setError('')} />

      {/* Filter & Count Bar */}
      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
        <div className="relative w-full max-w-sm">
          <Search className="pointer-events-none absolute top-1/2 left-3.5 h-4 w-4 -translate-y-1/2 text-slate-500" />
          <input
            type="text"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder="Filter documents by filename..."
            className="w-full rounded-xl border border-slate-800 bg-slate-900 py-2 pr-4 pl-10 text-sm text-white placeholder-slate-500 outline-none transition focus:border-indigo-500"
          />
        </div>
        <span className="text-xs text-slate-400">
          Showing {filteredDocuments.length} of {documents.length} documents
        </span>
      </div>

      {isLoading ? (
        <div className="flex items-center justify-center py-16">
          <Spinner size="lg" />
        </div>
      ) : filteredDocuments.length === 0 ? (
        <EmptyState
          icon={FileText}
          title={documents.length === 0 ? 'Your library is empty' : 'No matching documents'}
          description={
            documents.length === 0
              ? 'Upload a PDF above to extract text, index embeddings, and start asking questions.'
              : 'Try a different filename search term.'
          }
        />
      ) : (
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
          {filteredDocuments.map((doc) => (
            <DocumentCard
              key={doc.id}
              document={doc}
              isSelected={selectedIds.includes(doc.id)}
              onToggleSelect={toggleSelect}
              onDeleteRequest={setDocToDelete}
            />
          ))}
        </div>
      )}

      <ConfirmModal
        isOpen={Boolean(docToDelete)}
        title="Delete Document"
        description={`Are you sure you want to permanently delete "${docToDelete?.original_filename}"? This removes the PDF file, vector embeddings, and cached summary.`}
        confirmLabel="Delete Document"
        isProcessing={isDeleting}
        onConfirm={handleConfirmDelete}
        onCancel={() => !isDeleting && setDocToDelete(null)}
      />
    </div>
  );
}
