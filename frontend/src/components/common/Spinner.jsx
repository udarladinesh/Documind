import { Loader2 } from 'lucide-react';

export function Spinner({ size = 'md', className = '' }) {
  const sizeClass =
    size === 'sm' ? 'h-4 w-4' : size === 'lg' ? 'h-8 w-8' : 'h-5 w-5';
  return <Loader2 className={`animate-spin text-indigo-400 ${sizeClass} ${className}`} />;
}

export function FullPageLoader({ message = 'Loading DocuMind...' }) {
  return (
    <div className="flex min-h-screen flex-col items-center justify-center bg-slate-950 text-slate-200">
      <Spinner size="lg" />
      <p className="mt-3 text-sm text-slate-400">{message}</p>
    </div>
  );
}
