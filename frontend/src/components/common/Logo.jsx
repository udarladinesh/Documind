import { Sparkles } from 'lucide-react';

export function Logo({ size = 'md', showTagline = false }) {
  const iconSizes = size === 'sm' ? 'h-8 w-8' : 'h-9 w-9';
  const textSizes = size === 'sm' ? 'text-base' : 'text-lg';

  return (
    <div className="flex items-center gap-2.5 select-none">
      <div
        className={`${iconSizes} rounded-xl bg-gradient-to-br from-indigo-500 via-violet-500 to-cyan-400 p-[1px] shadow-lg shadow-indigo-500/20`}
      >
        <div className="flex h-full w-full items-center justify-center rounded-[11px] bg-slate-950/90">
          <Sparkles className="h-4 w-4 text-cyan-300" />
        </div>
      </div>
      <div className="flex flex-col leading-none">
        <span className={`${textSizes} font-semibold tracking-tight text-white`}>
          Docu<span className="text-cyan-400">Mind</span>
        </span>
        {showTagline && (
          <span className="mt-0.5 text-[10px] font-medium uppercase tracking-wider text-slate-400">
            Document AI
          </span>
        )}
      </div>
    </div>
  );
}
