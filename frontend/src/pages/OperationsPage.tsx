import {
  Activity,
  ArrowLeftRight,
  Database,
  Layers,
  Lock,
  MessageSquareText,
  RefreshCw,
  Server,
  ShieldCheck,
} from 'lucide-react';
import { useOutletContext } from 'react-router';
import { useTranslation } from 'react-i18next';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Card } from '@/components/ui/Card';
import { StatusDot } from '@/components/ui/StatusDot';
import type { AppHealthContext } from '@/layouts/AppShell';

const MODULE_META = [
  { key: 'rag', live: true, icon: MessageSquareText },
  { key: 'health', live: true, icon: Server },
  { key: 'transactions', live: false, icon: ArrowLeftRight },
  { key: 'complaints', live: false, icon: ShieldCheck },
  { key: 'agentActivity', live: false, icon: Activity },
  { key: 'auth', live: false, icon: Lock },
] as const;

export function OperationsPage() {
  const { t } = useTranslation();
  const { health, healthStatus, refreshHealth } = useOutletContext<AppHealthContext>();

  const isOffline = healthStatus === 'offline';

  return (
    <div className="mx-auto w-full max-w-6xl space-y-6 px-4 py-6 sm:px-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-lg font-semibold tracking-tight text-navy-900">
            {t('operations.pageTitle')}
          </h1>
          <p className="mt-1 text-sm text-slate-500">{t('operations.pageSubtitle')}</p>
        </div>
        <Button variant="secondary" size="sm" onClick={refreshHealth}>
          <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
          <span>{t('health.refresh')}</span>
        </Button>
      </div>

      {isOffline && (
        <div
          role="alert"
          className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800"
        >
          {t('operations.offlineBanner')}
        </div>
      )}

      {/* Live Backend Readiness (strictly from GET /health — no invented metrics) */}
      <section className="space-y-3">
        <h2 className="text-xs font-semibold uppercase tracking-wide text-slate-500">
          {t('operations.backendHealthTitle')}
        </h2>
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <Card className="p-4">
            <div className="flex items-center justify-between text-xs text-slate-500">
              <span>{t('operations.statusLabel')}</span>
              <StatusDot
                tone={
                  healthStatus === 'online'
                    ? 'online'
                    : healthStatus === 'index_missing'
                      ? 'warning'
                      : healthStatus === 'offline'
                        ? 'offline'
                        : 'loading'
                }
              />
            </div>
            <div className="mt-2 text-base font-semibold text-navy-900">
              {health ? t('operations.available') : t('operations.unavailable')}
            </div>
          </Card>

          <Card className="p-4">
            <div className="flex items-center justify-between text-xs text-slate-500">
              <span>{t('operations.indexLabel')}</span>
              <Database className="h-4 w-4 text-teal-700" aria-hidden="true" />
            </div>
            <div className="mt-2 text-base font-semibold text-navy-900">
              {health
                ? health.index_available
                  ? t('operations.available')
                  : t('operations.unavailable')
                : t('operations.unknown')}
            </div>
          </Card>

          <Card className="p-4">
            <div className="text-xs text-slate-500">{t('operations.chunksLabel')}</div>
            <div className="mt-2 font-mono text-base font-semibold tabular-nums text-navy-900">
              {health ? health.indexed_chunks : t('operations.unknown')}
            </div>
          </Card>

          <Card className="p-4">
            <div className="text-xs text-slate-500">{t('operations.generationLabel')}</div>
            <div className="mt-2 truncate font-mono text-xs font-medium text-navy-900">
              {health
                ? `${health.llm_provider} · ${health.llm_model}`
                : t('operations.unknown')}
            </div>
            <div className="mt-1 truncate font-mono text-[11px] text-slate-400">
              {health ? `${t('operations.embeddingLabel')}: ${health.embedding_model}` : ''}
            </div>
          </Card>
        </div>
      </section>

      {/* Honest Platform Capability Matrix */}
      <section className="space-y-3">
        <h2 className="text-xs font-semibold uppercase tracking-wide text-slate-500">
          {t('operations.modulesTitle')}
        </h2>
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
          {MODULE_META.map(({ key, live, icon: Icon }) => (
            <Card key={key} className="flex flex-col justify-between p-5">
              <div>
                <div className="flex items-start justify-between gap-2">
                  <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-navy-50 text-navy-800">
                    <Icon className="h-4.5 w-4.5" aria-hidden="true" />
                  </div>
                  <Badge tone={live ? 'success' : 'neutral'}>
                    {t(`operations.modules.${key}.status`)}
                  </Badge>
                </div>
                <h3 className="mt-3 text-sm font-semibold text-navy-900">
                  {t(`operations.modules.${key}.title`)}
                </h3>
                <p className="mt-1.5 text-xs leading-relaxed text-slate-600">
                  {t(`operations.modules.${key}.description`)}
                </p>
              </div>
              <div className="mt-4 border-t border-slate-100 pt-2.5 font-mono text-[11px] text-slate-500">
                {t(`operations.modules.${key}.endpoint`)}
              </div>
            </Card>
          ))}
        </div>
      </section>

      {/* Architectural Separation Note */}
      <Card className="border-navy-100 bg-navy-50/50 p-5">
        <div className="flex items-start gap-3">
          <Layers className="mt-0.5 h-5 w-5 shrink-0 text-navy-700" aria-hidden="true" />
          <div>
            <h3 className="text-sm font-semibold text-navy-900">
              {t('operations.layerNoticeTitle')}
            </h3>
            <p className="mt-1 text-xs leading-relaxed text-slate-600">
              {t('operations.layerNoticeBody')}
            </p>
          </div>
        </div>
      </Card>
    </div>
  );
}
