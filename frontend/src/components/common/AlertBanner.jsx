import { AlertCircle, CheckCircle2, Info, X } from 'lucide-react';

const VARIANT_CLASSES = {
  error: 'border-rose-500/30 bg-rose-500/10 text-rose-200',
  success: 'border-emerald-500/30 bg-emerald-500/10 text-emerald-200',
  info: 'border-cyan-500/30 bg-cyan-500/10 text-cyan-200',
};

const ICONS = {
  error: AlertCircle,
  success: CheckCircle2,
  info: Info,
};

export function AlertBanner({ variant = 'error', message, onDismiss, className = '' }) {
  if (!message) return null;
  const Icon = ICONS[variant] || AlertCircle;
  const style = VARIANT_CLASSES[variant] || VARIANT_CLASSES.error;

  return (
    <div
      role="alert"
      className={`flex items-start justify-between gap-3 rounded-xl border px-4 py-3 text-sm ${style} ${className}`}
    >
      <div className="flex items-start gap-2.5">
        <Icon className="mt-0.5 h-4 w-4 shrink-0" />
        <span>{message}</span>
      </div>
      {onDismiss && (
        <button
          type="button"
          onClick={onDismiss}
          className="rounded-lg p-0.5 opacity-70 transition hover:bg-white/10 hover:opacity-100"
          aria-label="Dismiss message"
        >
          <X className="h-4 w-4" />
        </button>
      )}
    </div>
  );
}
