import { useCallback, useEffect, useState } from 'react';
import {
  Activity,
  ArrowLeftRight,
  Globe,
  LayoutDashboard,
  Menu,
  MessageSquareText,
  RefreshCw,
  ShieldCheck,
  X,
} from 'lucide-react';
import { NavLink, Outlet } from 'react-router';
import { useTranslation } from 'react-i18next';
import { apiClient } from '@/api/client';
import { Badge } from '@/components/ui/Badge';
import { StatusDot } from '@/components/ui/StatusDot';
import { toggleUiLanguage } from '@/i18n';
import type { HealthResponse } from '@/types/api';
import { cn } from '@/utils/cn';

export interface AppHealthContext {
  health: HealthResponse | null;
  healthStatus: 'loading' | 'online' | 'index_missing' | 'offline';
  refreshHealth: () => void;
}

const NAV_ITEMS = [
  { to: '/', labelKey: 'nav.support', icon: MessageSquareText, live: true, end: true },
  { to: '/operations', labelKey: 'nav.operations', icon: LayoutDashboard, live: true, end: false },
  { to: '/transactions', labelKey: 'nav.transactions', icon: ArrowLeftRight, live: false, end: false },
  { to: '/complaints', labelKey: 'nav.complaints', icon: ShieldCheck, live: false, end: false },
  { to: '/agent-activity', labelKey: 'nav.agentActivity', icon: Activity, live: false, end: false },
] as const;

export function AppShell() {
  const { t } = useTranslation();
  const [mobileOpen, setMobileOpen] = useState(false);
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [healthStatus, setHealthStatus] = useState<
    'loading' | 'online' | 'index_missing' | 'offline'
  >('loading');

  const refreshHealth = useCallback(() => {
    setHealthStatus('loading');
    const controller = new AbortController();
    apiClient
      .getHealth(controller.signal)
      .then((data) => {
        setHealth(data);
        setHealthStatus(data.index_available ? 'online' : 'index_missing');
      })
      .catch(() => {
        setHealth(null);
        setHealthStatus('offline');
      });
    return () => controller.abort();
  }, []);

  useEffect(() => {
    return refreshHealth();
  }, [refreshHealth]);

  const statusTone =
    healthStatus === 'online'
      ? 'online'
      : healthStatus === 'index_missing'
        ? 'warning'
        : healthStatus === 'offline'
          ? 'offline'
          : 'loading';

  const statusLabel =
    healthStatus === 'online'
      ? t('health.online')
      : healthStatus === 'index_missing'
        ? t('health.indexMissing')
        : healthStatus === 'offline'
          ? t('health.offline')
          : t('health.checking');

  const sidebarContent = (
    <div className="flex h-full flex-col bg-navy-950 text-slate-200">
      <div className="flex h-16 items-center justify-between border-b border-navy-800/80 px-5">
        <div className="flex items-center gap-2.5">
          <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-teal-500/15 ring-1 ring-teal-400/30">
            <span className="text-sm font-bold text-teal-400">P</span>
          </div>
          <div className="leading-tight">
            <div className="text-sm font-semibold tracking-tight text-white">
              {t('brand.name')}
            </div>
            <div className="text-[11px] text-navy-300">{t('brand.tagline')}</div>
          </div>
        </div>
        <button
          type="button"
          onClick={() => setMobileOpen(false)}
          aria-label={t('nav.menuClose')}
          className="rounded-md p-1 text-navy-300 hover:bg-navy-800 hover:text-white lg:hidden cursor-pointer"
        >
          <X className="h-5 w-5" />
        </button>
      </div>

      <nav className="flex-1 space-y-1 px-3 py-4" aria-label="Primary">
        {NAV_ITEMS.map(({ to, labelKey, icon: Icon, live, end }) => (
          <NavLink
            key={to}
            to={to}
            end={end}
            onClick={() => setMobileOpen(false)}
            className={({ isActive }) =>
              cn(
                'flex items-center justify-between rounded-lg px-3 py-2 text-sm font-medium transition-colors',
                isActive
                  ? 'bg-navy-800 text-white'
                  : 'text-navy-200 hover:bg-navy-900 hover:text-white',
              )
            }
          >
            <span className="flex items-center gap-2.5 truncate">
              <Icon className="h-4 w-4 shrink-0 text-teal-400" aria-hidden="true" />
              <span className="truncate">{t(labelKey)}</span>
            </span>
            <Badge
              tone={live ? 'teal' : 'neutral'}
              className={cn(
                'text-[10px] px-1.5 py-0 border-transparent',
                live
                  ? 'bg-emerald-500/15 text-emerald-300'
                  : 'bg-navy-800 text-navy-300',
              )}
            >
              {live ? t('nav.live') : t('nav.planned')}
            </Badge>
          </NavLink>
        ))}
      </nav>

      <div className="border-t border-navy-800/80 px-4 py-3 text-[11px] text-navy-300">
        {t('brand.demoNotice')}
      </div>
    </div>
  );

  return (
    <div className="flex h-full overflow-hidden bg-slate-50">
      {/* Desktop sidebar */}
      <aside className="hidden w-64 shrink-0 border-e border-navy-900 lg:block">
        {sidebarContent}
      </aside>

      {/* Mobile drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div
            className="fixed inset-0 bg-navy-950/60"
            onClick={() => setMobileOpen(false)}
            aria-hidden="true"
          />
          <aside className="relative z-10 w-64 max-w-[82vw] shadow-xl">
            {sidebarContent}
          </aside>
        </div>
      )}

      {/* Main area */}
      <div className="flex min-w-0 flex-1 flex-col overflow-hidden">
        <header className="flex h-14 shrink-0 items-center justify-between gap-3 border-b border-slate-200 bg-white px-4 sm:px-6">
          <div className="flex items-center gap-2.5">
            <button
              type="button"
              onClick={() => setMobileOpen(true)}
              aria-label={t('nav.menuOpen')}
              className="rounded-lg p-1.5 text-slate-600 hover:bg-slate-100 lg:hidden cursor-pointer"
            >
              <Menu className="h-5 w-5" />
            </button>
            <div className="flex items-center gap-2 rounded-full border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs font-medium text-slate-700">
              <StatusDot tone={statusTone} />
              <span>{statusLabel}</span>
              <button
                type="button"
                onClick={() => refreshHealth()}
                title={t('health.refresh')}
                aria-label={t('health.refresh')}
                className="ms-0.5 rounded-full p-0.5 text-slate-400 hover:bg-slate-200/70 hover:text-slate-700 cursor-pointer"
              >
                <RefreshCw className="h-3 w-3" />
              </button>
            </div>
          </div>

          <button
            type="button"
            onClick={() => toggleUiLanguage()}
            className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 text-xs font-medium text-slate-700 hover:bg-slate-50 hover:border-slate-300 transition-colors cursor-pointer"
          >
            <Globe className="h-3.5 w-3.5 text-teal-700" aria-hidden="true" />
            <span>{t('nav.switchLanguage')}</span>
          </button>
        </header>

        <main className="min-h-0 flex-1 overflow-auto">
          <Outlet
            context={{ health, healthStatus, refreshHealth } satisfies AppHealthContext}
          />
        </main>
      </div>
    </div>
  );
}
