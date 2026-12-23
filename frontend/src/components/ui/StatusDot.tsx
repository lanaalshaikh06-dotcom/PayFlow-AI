import { cn } from '@/utils/cn';

type DotTone = 'online' | 'warning' | 'offline' | 'loading';

const dotClasses: Record<DotTone, string> = {
  online: 'bg-emerald-500',
  warning: 'bg-amber-500',
  offline: 'bg-rose-500',
  loading: 'bg-slate-400 animate-pulse',
};

export function StatusDot({ tone, className }: { tone: DotTone; className?: string }) {
  return (
    <span
      aria-hidden="true"
      className={cn('inline-block h-2 w-2 rounded-full shrink-0', dotClasses[tone], className)}
    />
  );
}
