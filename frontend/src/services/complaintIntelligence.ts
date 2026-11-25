import type {
  Complaint,
  ComplaintCategory,
  EscalationTeam,
  LocalizedMessage,
  Priority,
  Transaction,
  TxWarning,
} from '@/types/domain';
import { normalize } from '@/utils/text';
import { businessDaysBetween, now } from '@/utils/time';
import { getWarnings, pendingForMinutes, thresholdMinutes } from './transactionService';
import { priorityForCategory } from './complaintService';

export type SuggestedActionKey =
  | 'ASSIGN_OWNER'
  | 'REQUEST_INFO'
  | 'ESCALATE_PAYMENT_OPS'
  | 'ESCALATE_SECURITY'
  | 'ESCALATE_DISPUTES'
  | 'VERIFY_PROVIDER_RECORD'
  | 'CONTACT_MERCHANT'
  | 'EXPLAIN_POLICY_AND_RESOLVE';

export interface SuggestedAction {
  key: SuggestedActionKey;
  team?: EscalationTeam;
}

export type EscalationReasonCode = 'UNAUTHORIZED' | 'INCONSISTENT' | 'DISPUTE' | 'NO_EVIDENCE' | 'UNRELIABLE';

export interface ComplaintAnalysis {
  detectedCategory: ComplaintCategory;
  confidence: number;
  priority: Priority;
  summary: LocalizedMessage;
  verifiedFacts: LocalizedMessage[];
  customerReported: LocalizedMessage[];
  policyRefs: string[];
  suggestedActions: SuggestedAction[];
  escalationReason?: LocalizedMessage;
  needsHuman: boolean;
  warnings: TxWarning[];
}

const KEYWORDS: Record<Exclude<ComplaintCategory, 'OTHER'>, string[]> = {
  DELAYED_TRANSFER: ['not received', "hasn't arrived", 'has not arrived', "hasn't received", 'deducted but', 'still processing', "didn't receive", 'لم يستلم', 'لم يصل', 'لم تصل', 'تأخر', 'تم خصم', 'قيد المعالجة'],
  DUPLICATE_CHARGE: ['twice', 'double', 'duplicate', 'two identical', 'charged again', 'مرتين', 'مكرر', 'مضاعف', 'متطابقان'],
  UNAUTHORIZED_TRANSACTION: ["didn't make", 'did not make', 'unauthorized', 'not me', "don't recognize", 'do not recognize', 'لم أقم', 'غير مصرح', 'لا أعرف هذه'],
  FAILED_PAYMENT: ['failed', 'declined', 'keeps failing', 'فشل', 'فشلت', 'رفض', 'تفشل'],
  MISSING_REFUND: ['refund', 'money back', 'استرداد', 'استرجاع'],
  INCORRECT_RECIPIENT: ['wrong recipient', 'wrong person', 'wrong wallet', 'by mistake', 'بالخطأ', 'شخص آخر', 'مستلم خاطئ', 'محفظة خاطئة'],
  UNEXPECTED_SUBSCRIPTION_CHARGE: ['subscription', 'cancelled', 'canceled', 'renew', 'اشتراك', 'ألغيت', 'تجديد', 'يتجدد'],
  ACCOUNT_ACCESS: ['log in', 'login', 'locked', 'lost access', 'access to my account', 'تسجيل الدخول', 'لا أستطيع الدخول', 'الوصول إلى حسابي', 'مقفل'],
  UNEXPECTED_FEE: ['fee', 'رسوم'],
};

const NORMALIZED = Object.fromEntries(
  Object.entries(KEYWORDS).map(([k, v]) => [k, v.map((w) => normalize(w))]),
) as Record<Exclude<ComplaintCategory, 'OTHER'>, string[]>;

export const POLICY_REFS: Record<ComplaintCategory, string[]> = {
  DELAYED_TRANSFER: ['POL-TXN-2', 'POL-TXN-1', 'POL-COMPLAINT-2'],
  DUPLICATE_CHARGE: ['POL-COMPLAINT-2', 'POL-TXN-3'],
  UNAUTHORIZED_TRANSACTION: ['POL-SECURITY-2', 'POL-COMPLAINT-2', 'POL-SUPPORT-2'],
  FAILED_PAYMENT: ['POL-TXN-1', 'POL-TXN-3'],
  MISSING_REFUND: ['POL-REFUND-1', 'POL-TXN-2'],
  INCORRECT_RECIPIENT: ['POL-REFUND-2', 'POL-COMPLAINT-2'],
  UNEXPECTED_SUBSCRIPTION_CHARGE: ['POL-REFUND-3', 'POL-FEES-3'],
  ACCOUNT_ACCESS: ['POL-SECURITY-2', 'POL-KYC-1'],
  UNEXPECTED_FEE: ['POL-FEES-2'],
  OTHER: ['POL-COMPLAINT-4', 'POL-SUPPORT-1'],
};

const NEEDS_TRANSACTION: ComplaintCategory[] = [
  'DELAYED_TRANSFER',
  'DUPLICATE_CHARGE',
  'UNAUTHORIZED_TRANSACTION',
  'FAILED_PAYMENT',
  'MISSING_REFUND',
  'INCORRECT_RECIPIENT',
  'UNEXPECTED_SUBSCRIPTION_CHARGE',
  'UNEXPECTED_FEE',
];

export function detectCategory(
  text: string,
  tx: Transaction | undefined,
  warnings: TxWarning[],
): { category: ComplaintCategory; confidence: number } {
  const t = normalize(text);
  const scores = new Map<ComplaintCategory, number>();
  for (const [cat, words] of Object.entries(NORMALIZED) as [Exclude<ComplaintCategory, 'OTHER'>, string[]][]) {
    const hits = words.filter((w) => t.includes(w)).length;
    if (hits) scores.set(cat, hits);
  }
  const add = (c: ComplaintCategory, n: number) => scores.set(c, (scores.get(c) ?? 0) + n);
  if (tx) {
    if (warnings.includes('DUPLICATE_SUSPECTED')) add('DUPLICATE_CHARGE', 3);
    if (tx.type === 'SUBSCRIPTION_PAYMENT') add('UNEXPECTED_SUBSCRIPTION_CHARGE', 1);
    if (tx.type === 'REFUND' && warnings.includes('EXCEEDS_SLA')) add('MISSING_REFUND', 3);
    if (tx.type === 'WALLET_TRANSFER' && warnings.includes('EXCEEDS_SLA')) add('DELAYED_TRANSFER', 2);
    if (tx.status === 'FAILED') add('FAILED_PAYMENT', 1);
    if (warnings.includes('UNUSUAL_ACTIVITY')) add('UNAUTHORIZED_TRANSACTION', 2);
  }
  const ranked = [...scores.entries()].sort((a, b) => b[1] - a[1]);
  if (ranked.length === 0) return { category: 'OTHER', confidence: 0.4 };
  const [top, second] = [ranked[0], ranked[1]];
  const conf = Math.min(0.97, Math.max(0.5, 0.55 + 0.1 * top[1] - 0.12 * (second?.[1] ?? 0)));
  return { category: top[0], confidence: Math.round(conf * 100) / 100 };
}

export function analyzeComplaint(
  complaint: Complaint,
  tx: Transaction | undefined,
  allTx: Transaction[],
  ref: number = now(),
): ComplaintAnalysis {
  const warnings = tx ? getWarnings(tx, allTx, ref) : [];
  const { category, confidence } = detectCategory(complaint.description, tx, warnings);
  const priority = priorityForCategory(category);

  // --- Verified facts (from transaction records only)
  const facts: LocalizedMessage[] = [];
  let elapsedLabel = '';
  if (!tx) {
    facts.push({ key: 'ai.facts.noTransaction' });
  } else {
    facts.push({ key: `ai.facts.txSummary.${tx.type}`, params: { id: tx.id, amount: tx.amount.toFixed(2) } });
    facts.push({ key: `ai.facts.txStatus.${tx.status}`, params: { id: tx.id } });
    const threshold = thresholdMinutes(tx.type);
    if (tx.status === 'PENDING' || tx.status === 'PROCESSING') {
      if (threshold !== null) {
        const minutes = pendingForMinutes(tx, ref);
        elapsedLabel = String(minutes);
        facts.push({ key: minutes > threshold ? 'ai.facts.overThreshold' : 'ai.facts.withinThreshold', params: { minutes, threshold } });
      }
    }
    if (tx.type === 'REFUND' && warnings.includes('EXCEEDS_SLA')) {
      const approved = tx.events.find((e) => e.code === 'REFUND_APPROVED');
      if (approved) facts.push({ key: 'ai.facts.refundOverdue', params: { days: businessDaysBetween(approved.at, ref) } });
    }
    if (warnings.includes('MISSING_REVERSAL')) facts.push({ key: 'ai.facts.debitedNoReversal' });
    else if (tx.status === 'FAILED' && tx.events.some((e) => e.code === 'REVERSED')) facts.push({ key: 'ai.facts.reversalRecorded' });
    if (warnings.includes('DUPLICATE_SUSPECTED')) {
      const other = allTx.find(
        (o) =>
          o.id !== tx.id &&
          o.customerId === tx.customerId &&
          o.type === tx.type &&
          o.amount === tx.amount &&
          (o.merchantId ?? o.recipient?.identifier) === (tx.merchantId ?? tx.recipient?.identifier) &&
          Math.abs(new Date(o.createdAt).getTime() - new Date(tx.createdAt).getTime()) <= 10 * 60_000,
      );
      facts.push({ key: 'ai.facts.duplicateOf', params: { id: other?.id ?? '—' } });
    }
    if (warnings.includes('PROVIDER_MISMATCH')) facts.push({ key: 'ai.facts.providerMismatch', params: { internal: tx.status, provider: tx.providerStatus ?? '—' } });
    const cancel = tx.events.find((e) => e.code === 'SUBSCRIPTION_CANCELLED');
    if (cancel) {
      const created = tx.events.find((e) => e.code === 'CREATED')?.at ?? tx.createdAt;
      if (cancel.at < created) {
        facts.push({ key: 'ai.facts.cancellationBeforeCharge', params: { days: Math.max(1, Math.round((new Date(created).getTime() - new Date(cancel.at).getTime()) / 86_400_000)) } });
      }
    }
    if (warnings.includes('LIMIT_EXCEEDED')) facts.push({ key: 'ai.facts.limitExceeded' });
    if (warnings.includes('UNUSUAL_ACTIVITY')) facts.push({ key: 'ai.facts.unusualActivity' });
  }

  const customerReported: LocalizedMessage[] = [
    { key: `ai.reported.${category}`, params: { txId: tx?.id ?? '—', amount: tx ? tx.amount.toFixed(2) : '—' } },
  ];
  if (complaint.category !== category) customerReported.push({ key: 'ai.reported.selectedDiffers' });

  // --- Escalation (spec §6.4)
  let reasonCode: EscalationReasonCode | undefined;
  if (category === 'UNAUTHORIZED_TRANSACTION' || category === 'ACCOUNT_ACCESS') reasonCode = 'UNAUTHORIZED';
  else if (warnings.includes('PROVIDER_MISMATCH') || warnings.includes('MISSING_REVERSAL')) reasonCode = 'INCONSISTENT';
  else if (!tx && NEEDS_TRANSACTION.includes(category) && category !== 'UNEXPECTED_FEE') reasonCode = 'NO_EVIDENCE';
  else if (category === 'OTHER') reasonCode = 'UNRELIABLE';
  else if (category === 'DUPLICATE_CHARGE' || category === 'INCORRECT_RECIPIENT' || (category === 'MISSING_REFUND' && warnings.includes('EXCEEDS_SLA')) || (category === 'DELAYED_TRANSFER' && warnings.includes('EXCEEDS_SLA'))) {
    reasonCode = 'DISPUTE';
  }
  const escalationReason = reasonCode ? ({ key: `ai.escalation.${reasonCode}` } as LocalizedMessage) : undefined;

  // --- Suggested actions
  const actions: SuggestedAction[] = [];
  if (!complaint.assigneeId) actions.push({ key: 'ASSIGN_OWNER' });
  switch (category) {
    case 'DELAYED_TRANSFER':
      actions.push({ key: 'VERIFY_PROVIDER_RECORD' });
      if (warnings.includes('EXCEEDS_SLA')) actions.push({ key: 'ESCALATE_PAYMENT_OPS', team: 'PAYMENT_OPERATIONS' });
      else actions.push({ key: 'EXPLAIN_POLICY_AND_RESOLVE' });
      break;
    case 'DUPLICATE_CHARGE':
      actions.push({ key: 'CONTACT_MERCHANT' }, { key: 'ESCALATE_PAYMENT_OPS', team: 'PAYMENT_OPERATIONS' });
      break;
    case 'UNAUTHORIZED_TRANSACTION':
      actions.push({ key: 'ESCALATE_SECURITY', team: 'SECURITY' });
      break;
    case 'FAILED_PAYMENT':
      actions.push({ key: 'VERIFY_PROVIDER_RECORD' });
      actions.push(warnings.includes('MISSING_REVERSAL') ? { key: 'ESCALATE_PAYMENT_OPS', team: 'PAYMENT_OPERATIONS' } : { key: 'EXPLAIN_POLICY_AND_RESOLVE' });
      break;
    case 'MISSING_REFUND':
      actions.push({ key: 'CONTACT_MERCHANT' }, { key: 'REQUEST_INFO' });
      if (warnings.includes('EXCEEDS_SLA')) actions.push({ key: 'ESCALATE_PAYMENT_OPS', team: 'PAYMENT_OPERATIONS' });
      break;
    case 'INCORRECT_RECIPIENT':
      actions.push({ key: 'ESCALATE_DISPUTES', team: 'DISPUTES' }, { key: 'REQUEST_INFO' });
      break;
    case 'UNEXPECTED_SUBSCRIPTION_CHARGE':
      actions.push({ key: 'CONTACT_MERCHANT' });
      if (!tx?.events.some((e) => e.code === 'SUBSCRIPTION_CANCELLED')) actions.push({ key: 'REQUEST_INFO' });
      break;
    case 'ACCOUNT_ACCESS':
      actions.push({ key: 'ESCALATE_SECURITY', team: 'SECURITY' }, { key: 'REQUEST_INFO' });
      break;
    case 'UNEXPECTED_FEE':
      actions.push({ key: 'EXPLAIN_POLICY_AND_RESOLVE' });
      break;
    default:
      actions.push({ key: 'REQUEST_INFO' });
  }

  return {
    detectedCategory: category,
    confidence,
    priority,
    summary: { key: `ai.summary.${category}`, params: { customerId: complaint.customerId, txId: tx?.id ?? '—', amount: tx ? tx.amount.toFixed(2) : '—', elapsed: elapsedLabel || '—' } },
    verifiedFacts: facts,
    customerReported,
    policyRefs: POLICY_REFS[category],
    suggestedActions: actions,
    escalationReason,
    needsHuman: !!escalationReason,
    warnings,
  };
}
