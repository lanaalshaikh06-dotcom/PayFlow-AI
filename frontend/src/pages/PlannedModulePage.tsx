import { Activity, ArrowLeftRight, Info, ShieldCheck } from 'lucide-react';
import { Link } from 'react-router';
import { useTranslation } from 'react-i18next';
import { Badge } from '@/components/ui/Badge';
import { Card } from '@/components/ui/Card';

export type PlannedModuleKey = 'transactions' | 'complaints' | 'agentActivity';

const ICONS = {
  transactions: ArrowLeftRight,
  complaints: ShieldCheck,
  agentActivity: Activity,
} as const;

export function PlannedModulePage({ moduleKey }: { moduleKey: PlannedModuleKey }) {
  const { t } = useTranslation();
  const Icon = ICONS[moduleKey];
  const scope = t(`planned.${moduleKey}.scope`, { returnObjects: true }) as string[];
  const requirements = t(`planned.${moduleKey}.requirements`, {
    returnObjects: true,
  }) as string[];

  return (
    <div className="mx-auto w-full max-w-4xl space-y-6 px-4 py-6 sm:px-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex items-start gap-3">
          <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-navy-900 text-teal-400">
            <Icon className="h-5 w-5" aria-hidden="true" />
          </div>
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h1 className="text-lg font-semibold tracking-tight text-navy-900">
                {t(`planned.${moduleKey}.title`)}
              </h1>
              <Badge tone="warning">{t('planned.badge')}</Badge>
            </div>
            <p className="mt-1 text-sm text-slate-500">
              {t(`planned.${moduleKey}.subtitle`)}
            </p>
          </div>
        </div>
      </div>

      <Card className="border-amber-200 bg-amber-50/40 p-4">
        <div className="flex items-start gap-2.5 text-xs leading-relaxed text-amber-900">
          <Info className="mt-0.5 h-4 w-4 shrink-0 text-amber-700" aria-hidden="true" />
          <p>{t('planned.noFakeDataNotice')}</p>
        </div>
      </Card>

      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
        <Card className="p-5">
          <h2 className="text-xs font-semibold uppercase tracking-wide text-slate-500">
            {t('planned.plannedScope')}
          </h2>
          <ul className="mt-3 space-y-2 text-sm text-slate-700">
            {scope.map((item) => (
              <li key={item} className="flex items-start gap-2">
                <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-teal-600" />
                <span>{item}</span>
              </li>
            ))}
          </ul>
        </Card>

        <Card className="p-5">
          <h2 className="text-xs font-semibold uppercase tracking-wide text-slate-500">
            {t('planned.requiredContracts')}
          </h2>
          <ul className="mt-3 space-y-2 text-sm text-slate-700">
            {requirements.map((item) => (
              <li key={item} className="flex items-start gap-2">
                <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-navy-400" />
                <span>{item}</span>
              </li>
            ))}
          </ul>
        </Card>
      </div>

      <div className="flex flex-wrap gap-3">
        <Link
          to="/"
          className="inline-flex h-9 items-center rounded-lg bg-navy-900 px-4 text-xs font-medium text-white hover:bg-navy-800 transition-colors"
        >
          {t('planned.backToSupport')}
        </Link>
        <Link
          to="/operations"
          className="inline-flex h-9 items-center rounded-lg border border-slate-200 bg-white px-4 text-xs font-medium text-slate-700 hover:bg-slate-50 transition-colors"
        >
          {t('planned.backToOperations')}
        </Link>
      </div>
    </div>
  );
}
