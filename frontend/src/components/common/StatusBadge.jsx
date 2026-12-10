const STATUS_STYLES = {
  COMPLETED:
    'border-cyan-500/30 bg-cyan-500/10 text-cyan-300',
  PROCESSING:
    'border-amber-500/30 bg-amber-500/10 text-amber-300',
  FAILED:
    'border-rose-500/30 bg-rose-500/10 text-rose-300',
};

const DOT_STYLES = {
  COMPLETED: 'bg-cyan-400',
  PROCESSING: 'bg-amber-400 animate-pulse',
  FAILED: 'bg-rose-400',
};

export function StatusBadge({ status }) {
  const normalized = (status || 'PROCESSING').toUpperCase();
  const badgeStyle = STATUS_STYLES[normalized] || STATUS_STYLES.PROCESSING;
  const dotStyle = DOT_STYLES[normalized] || DOT_STYLES.PROCESSING;

  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-medium ${badgeStyle}`}
    >
      <span className={`h-1.5 w-1.5 rounded-full ${dotStyle}`} />
      {normalized.charAt(0) + normalized.slice(1).toLowerCase()}
    </span>
  );
}
