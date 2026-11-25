import type { ChatAction, ChatMessage, DemoState, Lang, LocalizedMessage, Transaction } from '@/types/domain';
import { containsSensitiveData, detectLanguage, normalize } from '@/utils/text';
import { getWarnings, pendingForMinutes, thresholdMinutes } from './transactionService';
import { now } from '@/utils/time';

export type Intent =
  | 'SENSITIVE_DATA'
  | 'UNAUTHORIZED'
  | 'TX_STATUS'
  | 'COMPLAINT_STATUS'
  | 'OUT_OF_SCOPE'
  | 'REPORT_PROBLEM'
  | 'FEES_LIMITS'
  | 'REFUND_TIME'
  | 'PROCESSING_TIMES'
  | 'REFUND_POLICY'
  | 'CANCELLATION'
  | 'SUBSCRIPTION'
  | 'HUMAN_AGENT'
  | 'GREETING'
  | 'UNSUPPORTED';

export type AssistantReply = Pick<ChatMessage, 'lang' | 'blocks' | 'citations' | 'actions' | 'transactionId' | 'complaintId'> & {
  intent: Intent;
};

const R = (...words: string[]): RegExp =>
  new RegExp(`(?<![\\p{L}\\p{N}])(?:ال)?(?:${words.map((w) => normalize(w)).join('|')})(?:s|es)?(?![\\p{L}\\p{N}])`, 'u');

const RX = {
  unauthorized: R('unauthorized', 'unauthorised', 'not me', "didn't make", 'did not make', "don't recognize", 'do not recognize', 'fraud', 'hacked', 'stolen', 'لم أقم', 'غير مصرح', 'احتيال', 'اختراق', 'لا أعرف هذه', 'مسروق'),
  oos: R('bank', 'withdraw', 'withdrawal', 'abroad', 'international', 'remittance', 'exchange rate', 'forex', 'crypto', 'bitcoin', 'loan', 'سحب', 'بنك', 'بنكي', 'حوالة', 'دولي', 'صرف', 'عملات', 'قرض'),
  fee: R('fee', 'cost', 'price', 'رسوم', 'رسم', 'تكلفة', 'يكلف', 'كلفة'),
  limit: R('limit', 'maximum', 'max', 'cap', 'حد', 'حدود', 'سقف', 'أقصى', 'اقصى'),
  time: R('how long', 'processing time', 'how fast', 'when will', 'how many days', 'take', 'takes', 'كم يستغرق', 'يستغرق', 'مدة', 'متى', 'كم يوم', 'كم تستغرق'),
  refund: R('refund', 'money back', 'استرداد', 'استرجاع', 'إرجاع'),
  cancel: R('cancel', 'cancellation', 'إلغاء', 'الغاء', 'ألغي', 'الغي'),
  subscription: R('subscription', 'اشتراك', 'اشتراكات', 'اشتراكي'),
  human: R('human', 'agent', 'representative', 'someone', 'talk to', 'speak to', 'موظف', 'بشري', 'ممثل', 'اتحدث مع', 'أكلم', 'اكلم'),
  greeting: R('hello', 'hi', 'hey', 'good morning', 'good evening', 'مرحبا', 'أهلا', 'اهلا', 'السلام عليكم', 'صباح الخير', 'مساء الخير'),
  delay: R('deducted', 'not received', "didn't receive", 'did not receive', "hasn't arrived", 'has not arrived', 'لم يصل', 'لم يستلم', 'لم يستلمه', 'تم خصم', 'خصم'),
  dup: R('twice', 'double', 'duplicate', 'duplicated', 'مرتين', 'مكرر', 'مضاعف'),
  refundProblem: R('missing', 'never', 'still', "haven't", "hasn't", 'not', 'waiting', 'late', 'delay', 'delayed', 'لم', 'ما زلت', 'تأخر', 'متأخر'),
};

const TX_RE = /\bTX-\d{3,4}\b/i;
const C_RE = /\bC-\d{3,4}\b/i;

const block = (key: string, params?: LocalizedMessage['params']): LocalizedMessage => ({ key: `assistant.replies.${key}`, params });

export function respond(input: { text: string; customerId: string; state: Pick<DemoState, 'transactions' | 'complaints'> }, ref: number = now()): AssistantReply {
  const { text, customerId, state } = input;
  const lang: Lang = detectLanguage(text);
  const n = normalize(text.replace(/[’‘]/g, "'"));
  const reply = (intent: Intent, r: Omit<AssistantReply, 'lang' | 'intent'>): AssistantReply => ({ intent, lang, ...r });

  if (containsSensitiveData(text)) {
    return reply('SENSITIVE_DATA', { blocks: [block('sensitive')], citations: ['POL-SECURITY-1'] });
  }

  if (RX.unauthorized.test(n)) {
    return reply('UNAUTHORIZED', {
      blocks: [block('unauthorized')],
      citations: ['POL-SECURITY-2'],
      actions: [{ labelKey: 'assistant.actions.reportUnauthorized', to: '/customer/complaints/new?category=UNAUTHORIZED_TRANSACTION' }],
    });
  }

  const txMatch = TX_RE.exec(text);
  if (txMatch) {
    const id = txMatch[0].toUpperCase();
    const tx = state.transactions.find((t) => t.id === id && t.customerId === customerId);
    if (!tx) return reply('TX_STATUS', { blocks: [block('txNotFound', { id })], citations: ['POL-SECURITY-1'] });
    return reply('TX_STATUS', txReply(tx, state.transactions, ref));
  }

  const cMatch = C_RE.exec(text);
  if (cMatch) {
    const id = cMatch[0].toUpperCase();
    const c = state.complaints.find((x) => x.id === id && x.customerId === customerId);
    if (!c) return reply('COMPLAINT_STATUS', { blocks: [block('complaintNotFound', { id })], citations: ['POL-SECURITY-1'] });
    return reply('COMPLAINT_STATUS', {
      blocks: [block(`complaintStatus.${c.status}`, { id })],
      complaintId: c.id,
      citations: ['POL-COMPLAINT-3'],
      actions: [{ labelKey: 'assistant.actions.viewComplaint', to: `/customer/complaints/${c.id}` }],
    });
  }

  if (RX.oos.test(n)) return reply('OUT_OF_SCOPE', { blocks: [block('outOfScope')], citations: ['POL-OVERVIEW-2'] });

  const isRefund = RX.refund.test(n);
  if (RX.dup.test(n)) {
    return reply('REPORT_PROBLEM', {
      blocks: [block('problem.duplicate')],
      citations: ['POL-COMPLAINT-2'],
      actions: [{ labelKey: 'assistant.actions.reportDuplicate', to: '/customer/complaints/new?category=DUPLICATE_CHARGE' }],
    });
  }
  if (isRefund && RX.refundProblem.test(n) && !RX.time.test(n)) {
    return reply('REPORT_PROBLEM', {
      blocks: [block('problem.refund')],
      citations: ['POL-REFUND-1', 'POL-TXN-2'],
      actions: [{ labelKey: 'assistant.actions.reportMissingRefund', to: '/customer/complaints/new?category=MISSING_REFUND' }],
    });
  }
  if (RX.delay.test(n) && !RX.fee.test(n)) {
    return reply('REPORT_PROBLEM', {
      blocks: [block('problem.delay')],
      citations: ['POL-TXN-2', 'POL-COMPLAINT-2'],
      actions: [
        { labelKey: 'assistant.actions.trackTransactions', to: '/customer/transactions?focus=search' },
        { labelKey: 'assistant.actions.reportDelayedTransfer', to: '/customer/complaints/new?category=DELAYED_TRANSFER' },
      ],
    });
  }

  const wantsFee = RX.fee.test(n);
  const wantsLimit = RX.limit.test(n);
  if (wantsFee || wantsLimit) {
    const blocks = [];
    const citations = [];
    if (wantsFee) {
      blocks.push(block('fees'));
      citations.push('POL-FEES-2');
    }
    if (wantsLimit) {
      blocks.push(block('limits'));
      citations.push('POL-FEES-1');
    }
    return reply('FEES_LIMITS', { blocks, citations });
  }

  if (isRefund && RX.time.test(n)) return reply('REFUND_TIME', { blocks: [block('refundTime')], citations: ['POL-TXN-2', 'POL-REFUND-1'] });
  if (RX.time.test(n)) return reply('PROCESSING_TIMES', { blocks: [block('processingTimes')], citations: ['POL-TXN-2'] });
  if (isRefund) return reply('REFUND_POLICY', { blocks: [block('refundPolicy')], citations: ['POL-REFUND-1', 'POL-REFUND-4'] });
  if (RX.subscription.test(n)) {
    return reply('SUBSCRIPTION', { blocks: [block('subscription')], citations: ['POL-REFUND-3', 'POL-FEES-3'] });
  }
  if (RX.cancel.test(n)) return reply('CANCELLATION', { blocks: [block('cancellation')], citations: ['POL-REFUND-2'] });

  const complaintAction: ChatAction = { labelKey: 'assistant.actions.newComplaint', to: '/customer/complaints/new' };
  if (RX.human.test(n)) return reply('HUMAN_AGENT', { blocks: [block('humanAgent')], citations: ['POL-SUPPORT-1'], actions: [complaintAction] });
  if (RX.greeting.test(n)) return reply('GREETING', { blocks: [block('greeting')] });

  return reply('UNSUPPORTED', { blocks: [block('unsupported')], actions: [complaintAction] });
}

function txReply(tx: Transaction, all: Transaction[], ref: number): Omit<AssistantReply, 'lang' | 'intent'> {
  const warnings = getWarnings(tx, all, ref);
  const blocks: LocalizedMessage[] = [block(`txStatus.${tx.status}`, { id: tx.id, amount: tx.amount.toFixed(2) })];
  const citations = ['POL-TXN-1'];
  const actions: ChatAction[] = [{ labelKey: 'assistant.actions.viewTransaction', to: `/customer/transactions/${tx.id}` }];
  const threshold = thresholdMinutes(tx.type);

  if ((tx.status === 'PENDING' || tx.status === 'PROCESSING') && threshold !== null) {
    blocks.push(block(warnings.includes('EXCEEDS_SLA') ? 'txOverSla' : 'txWithinSla', { id: tx.id, minutes: pendingForMinutes(tx, ref), threshold }));
    citations.push('POL-TXN-2');
  }
  if (tx.type === 'REFUND' && warnings.includes('EXCEEDS_SLA')) {
    blocks.push(block('txRefundOverdue', { id: tx.id }));
    citations.push('POL-TXN-2');
  }
  if (warnings.includes('EXCEEDS_SLA')) {
    actions.push({
      labelKey: tx.type === 'REFUND' ? 'assistant.actions.reportMissingRefund' : tx.type === 'WALLET_TRANSFER' ? 'assistant.actions.reportDelayedTransfer' : 'assistant.actions.reportProblem',
      to: `/customer/complaints/new?tx=${tx.id}${tx.type === 'REFUND' ? '&category=MISSING_REFUND' : tx.type === 'WALLET_TRANSFER' ? '&category=DELAYED_TRANSFER' : ''}`,
    });
  }
  if (warnings.includes('DUPLICATE_SUSPECTED')) {
    blocks.push(block('txDuplicate', { id: tx.id }));
    citations.push('POL-COMPLAINT-2');
    actions.push({ labelKey: 'assistant.actions.reportDuplicate', to: `/customer/complaints/new?tx=${tx.id}&category=DUPLICATE_CHARGE` });
  }
  if (warnings.includes('MISSING_REVERSAL')) {
    blocks.push(block('txMissingReversal', { id: tx.id }));
    actions.push({ labelKey: 'assistant.actions.reportProblem', to: `/customer/complaints/new?tx=${tx.id}&category=FAILED_PAYMENT` });
  }
  return { blocks, citations: [...new Set(citations)], actions, transactionId: tx.id };
}

export function titleFromText(text: string): string {
  const t = text.trim().replace(/\s+/g, ' ');
  return t.length > 42 ? `${t.slice(0, 42)}…` : t;
}
