import { ArrowLeft, Compass } from 'lucide-react';
import { Link } from 'react-router-dom';
import { useAuth } from '../hooks/useAuth';

export function NotFoundPage() {
  const { isAuthenticated } = useAuth();

  return (
    <div className="flex min-h-screen flex-col items-center justify-center bg-slate-950 px-4 text-center text-slate-100">
      <div className="mb-5 flex h-14 w-14 items-center justify-center rounded-2xl border border-slate-800 bg-slate-900 text-cyan-400">
        <Compass className="h-7 w-7" />
      </div>
      <p className="text-xs font-semibold uppercase tracking-widest text-indigo-400">
        404 Error
      </p>
      <h1 className="mt-2 text-3xl font-bold text-white">Page not found</h1>
      <p className="mt-2 max-w-md text-sm text-slate-400">
        The page you requested does not exist or may have been moved.
      </p>
      <Link
        to={isAuthenticated ? '/dashboard' : '/'}
        className="mt-6 inline-flex items-center gap-2 rounded-xl bg-indigo-600 px-5 py-2.5 text-sm font-medium text-white transition hover:bg-indigo-500"
      >
        <ArrowLeft className="h-4 w-4" />
        {isAuthenticated ? 'Back to Dashboard' : 'Back to Home'}
      </Link>
    </div>
  );
}
