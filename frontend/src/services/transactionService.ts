import type {
  LocalizedMessage,
  Transaction,
  TransactionStatus,
  TransactionType,
  TxWarning,
} from '@/types/domain';
import { businessDaysBetween, elapsedMinutes, now } from '@/utils/time';

export const LIMITS = {
  maxBalance: 2000,
  maxTransfer: 500,
  maxDailyTransfers: 1000,
  maxTopup: 500,
  maxDailyTopups: 1500,
  transferFee: 0.5,
} as const;

/** Escalation thresholds in minutes (spec §4.3). Refunds use business days instead. */
export function thresholdMinutes(type: TransactionType): number | null {
  switch (type) {
    case 'WALLET_TRANSFER':
    case 'WALLET_TOPUP':
    case 'SUBSCRIPTION_PAYMENT':
      return 30;
    case 'MERCHANT_PAYMENT':
      return 15;
    case 'REFUND':
      return null;
  }
}

export const REFUND_THRESHOLD_BUSINESS_DAYS = 10;

export const WARNING_ORDER: TxWarning[] = [
  'EXCEEDS_SLA',
  'PROVIDER_MISMATCH',
  'MISSING_REVERSAL',
  'DUPLICATE_SUSPECTED',
  'LIMIT_EXCEEDED',
  'UNUSUAL_ACTIVITY',
];

export const WARNING_SEVERITY: Record<TxWarning, 'high' | 'medium'> = {
  EXCEEDS_SLA: 'medium',
  PROVIDER_MISMATCH: 'high',
  MISSING_REVERSAL: 'high',
  DUPLICATE_SUSPECTED: 'medium',
  LIMIT_EXCEEDED: 'medium',
  UNUSUAL_ACTIVITY: 'high',
};

export function pendingForMinutes(tx: Transaction, ref: number = now()): number {
  return elapsedMinutes(tx.createdAt, ref);
}

export function getWarnings(tx: Transaction, all: Transaction[], ref: number = now()): TxWarning[] {
  const out = new Set<TxWarning>();
  const hasEvent = (code: string) => tx.events.some((e) => e.code === code);

  if (tx.type === 'REFUND') {
    if (tx.status === 'PROCESSING' || tx.status === 'PENDING') {
      const approved = tx.events.find((e) => e.code === 'REFUND_APPROVED');
      if (approved && businessDaysBetween(approved.at, ref) > REFUND_THRESHOLD_BUSINESS_DAYS) out.add('EXCEEDS_SLA');
    }
  } else if (tx.status === 'PENDING' || tx.status === 'PROCESSING') {
    const threshold = thresholdMinutes(tx.type);
    if (threshold !== null && pendingForMinutes(tx, ref) > threshold) out.add('EXCEEDS_SLA');
  }

  if ((tx.providerStatus === 'FAILED' && tx.status === 'COMPLETED') || (tx.providerStatus === 'CONFIRMED' && tx.status === 'FAILED')) {
    out.add('PROVIDER_MISMATCH');
  }

  if (tx.status === 'FAILED' && hasEvent('DEBITED') && !hasEvent('REVERSED')) out.add('MISSING_REVERSAL');

  if (tx.direction === 'OUT' && tx.type !== 'REFUND') {
    const counterpart = tx.merchantId ?? tx.recipient?.identifier;
    const dup = all.some(
      (o) =>
        o.id !== tx.id &&
        o.customerId === tx.customerId &&
        o.type === tx.type &&
        o.amount === tx.amount &&
        (o.merchantId ?? o.recipient?.identifier) === counterpart &&
        o.status !== 'FAILED' &&
        o.status !== 'CANCELLED' &&
        Math.abs(new Date(o.createdAt).getTime() - new Date(tx.createdAt).getTime()) <= 10 * 60_000,
    );
    if (dup && tx.status !== 'FAILED' && tx.status !== 'CANCELLED') out.add('DUPLICATE_SUSPECTED');
  }

  if ((tx.type === 'WALLET_TRANSFER' && tx.amount > LIMITS.maxTransfer) || (tx.type === 'WALLET_TOPUP' && tx.amount > LIMITS.maxTopup) || hasEvent('LIMIT_CHECK_FAILED')) {
    out.add('LIMIT_EXCEEDED');
  }

  if (tx.type === 'MERCHANT_PAYMENT' && tx.amount >= 400) {
    const h = new Date(tx.createdAt).getHours();
    if (h >= 0 && h < 5) out.add('UNUSUAL_ACTIVITY');
  }

  return WARNING_ORDER.filter((w) => out.has(w));
}

export function customerVisibleWarnings(warnings: TxWarning[]): TxWarning[] {
  return warnings.filter((w) => w !== 'PROVIDER_MISMATCH' && w !== 'UNUSUAL_ACTIVITY');
}

export interface NextStep {
  message: LocalizedMessage;
  citation?: string;
  action?: { labelKey: string; to: string };
}

export function getNextSteps(tx: Transaction, warnings: TxWarning[]): NextStep[] {
  const steps: NextStep[] = [];
  const reportTo = (category?: string) => `/customer/complaints/new?tx=${tx.id}${category ? `&category=${category}` : ''}`;

  if (warnings.includes('EXCEEDS_SLA')) {
    if (tx.type === 'REFUND') {
      steps.push({
        message: { key: 'nextSteps.refundOverdue', params: { id: tx.id } },
        citation: 'POL-TXN-2',
        action: { labelKey: 'nextSteps.reportMissingRefund', to: reportTo('MISSING_REFUND') },
      });
    } else {
      steps.push({
        message: { key: 'nextSteps.overThreshold', params: { id: tx.id, status: tx.status } },
        citation: 'POL-TXN-2',
        action: {
          labelKey: tx.type === 'WALLET_TRANSFER' ? 'nextSteps.reportDelayedTransfer' : 'nextSteps.reportProblem',
          to: reportTo(tx.type === 'WALLET_TRANSFER' ? 'DELAYED_TRANSFER' : undefined),
        },
      });
    }
  }
  if (warnings.includes('MISSING_REVERSAL')) {
    steps.push({
      message: { key: 'nextSteps.missingReversal', params: { id: tx.id } },
      citation: 'POL-TXN-1',
      action: { labelKey: 'nextSteps.reportProblem', to: reportTo('FAILED_PAYMENT') },
    });
  }
  if (warnings.includes('DUPLICATE_SUSPECTED')) {
    steps.push({
      message: { key: 'nextSteps.duplicate' },
      citation: 'POL-COMPLAINT-2',
      action: { labelKey: 'nextSteps.reportDuplicate', to: reportTo('DUPLICATE_CHARGE') },
    });
  }

  const byStatus = (s: TransactionStatus): boolean => tx.status === s;
  if (byStatus('PENDING') && !warnings.includes('EXCEEDS_SLA')) {
    steps.push({ message: { key: 'nextSteps.pendingWithin' }, citation: 'POL-TXN-1' });
  }
  if (byStatus('PROCESSING') && !warnings.includes('EXCEEDS_SLA')) {
    steps.push({ message: { key: 'nextSteps.processingWithin' }, citation: 'POL-TXN-1' });
  }
  if (byStatus('COMPLETED')) {
    if (tx.type === 'WALLET_TRANSFER' && tx.direction === 'OUT') steps.push({ message: { key: 'nextSteps.completedTransfer' }, citation: 'POL-REFUND-2' });
    if (tx.type === 'MERCHANT_PAYMENT') steps.push({ message: { key: 'nextSteps.completedMerchant' }, citation: 'POL-REFUND-2' });
    if (tx.type === 'SUBSCRIPTION_PAYMENT') steps.push({ message: { key: 'nextSteps.completedSubscription' }, citation: 'POL-REFUND-3' });
    if (tx.type === 'REFUND') steps.push({ message: { key: 'nextSteps.refundCompleted' } });
  }
  if (tx.type === 'REFUND' && (byStatus('PROCESSING') || byStatus('PENDING')) && !warnings.includes('EXCEEDS_SLA')) {
    steps.push({ message: { key: 'nextSteps.refundWindow' }, citation: 'POL-TXN-2' });
  }
  if (byStatus('FAILED') && !warnings.includes('MISSING_REVERSAL')) {
    steps.push({ message: { key: 'nextSteps.failed' }, citation: 'POL-TXN-1' });
  }
  if (byStatus('CANCELLED')) steps.push({ message: { key: 'nextSteps.cancelled' }, citation: 'POL-FEES-2' });
  if (steps.length === 0) steps.push({ message: { key: 'nextSteps.none' } });
  return steps;
}

export interface TxFilters {
  query?: string;
  type?: TransactionType | '';
  status?: TransactionStatus | '';
  from?: string;
  to?: string;
  warningsOnly?: boolean;
  warning?: TxWarning | '';
  /** map of tx id -> warnings, required when filtering by warnings */
  warningMap?: Map<string, TxWarning[]>;
  customerNames?: Map<string, string>;
}

export function filterTransactions(list: Transaction[], f: TxFilters): Transaction[] {
  const q = (f.query ?? '').trim().toLowerCase();
  const from = f.from ? new Date(`${f.from}T00:00:00`).getTime() : undefined;
  const to = f.to ? new Date(`${f.to}T23:59:59.999`).getTime() : undefined;
  return list.filter((t) => {
    if (q) {
      const hay = `${t.id} ${t.reference} ${t.customerId} ${f.customerNames?.get(t.customerId) ?? ''}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    if (f.type && t.type !== f.type) return false;
    if (f.status && t.status !== f.status) return false;
    const ts = new Date(t.createdAt).getTime();
    if (from !== undefined && ts < from) return false;
    if (to !== undefined && ts > to) return false;
    if (f.warningsOnly || f.warning) {
      const w = f.warningMap?.get(t.id) ?? [];
      if (f.warning ? !w.includes(f.warning) : w.length === 0) return false;
    }
    return true;
  });
}

export function sortByDateDesc<T extends { createdAt: string }>(list: T[]): T[] {
  return [...list].sort((a, b) => b.createdAt.localeCompare(a.createdAt));
}

export function buildWarningMap(all: Transaction[], ref: number = now()): Map<string, TxWarning[]> {
  const map = new Map<string, TxWarning[]>();
  for (const t of all) map.set(t.id, getWarnings(t, all, ref));
  return map;
}
