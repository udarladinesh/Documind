export function StatCard({ icon: Icon, label, value, subtitle, accent = 'indigo' }) {
  const accentClasses = {
    indigo: 'bg-indigo-500/10 text-indigo-400',
    cyan: 'bg-cyan-500/10 text-cyan-400',
    violet: 'bg-violet-500/10 text-violet-400',
  };

  return (
    <div className="rounded-2xl border border-slate-800/90 bg-slate-900/60 p-5 transition hover:border-slate-700">
      <div className="flex items-center justify-between">
        <span className="text-xs font-medium text-slate-400">{label}</span>
        {Icon && (
          <div
            className={`flex h-9 w-9 items-center justify-center rounded-xl ${
              accentClasses[accent] || accentClasses.indigo
            }`}
          >
            <Icon className="h-4 w-4" />
          </div>
        )}
      </div>
      <div className="mt-3 text-2xl font-bold tracking-tight text-white">
        {value}
      </div>
      {subtitle && <p className="mt-1 text-xs text-slate-500">{subtitle}</p>}
    </div>
  );
}
