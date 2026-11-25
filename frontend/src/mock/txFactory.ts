import type {
  Customer,
  Merchant,
  Party,
  Transaction,
  TransactionStatus,
  TransactionType,
  TxEvent,
  TxEventCode,
} from '@/types/domain';
import { MIN, addMs } from '@/utils/time';

export type EventSeq = Array<[TxEventCode, number, TxEvent['source']?]>;

/** Builds an event list. Offsets are minutes after `createdAt`; they can be negative. Result is chronological. */
export function buildEvents(txId: string, createdAt: string, seq: EventSeq): TxEvent[] {
  return seq
    .map(([code, minutes, source], i) => ({
      id: `${txId}-E${i + 1}`,
      at: addMs(createdAt, Math.round(minutes * MIN)),
      code,
      source: source ?? 'INTERNAL',
    }))
    .sort((a, b) => a.at.localeCompare(b.at));
}

/** Default event histories derived from the type and status (spec §4.2 / §4.3). */
export function defaultSequence(type: TransactionType, status: TransactionStatus): EventSeq {
  switch (type) {
    case 'WALLET_TRANSFER':
      switch (status) {
        case 'COMPLETED':
          return [['CREATED', 0], ['FEE_DISPLAYED', 0.05], ['DEBITED', 0.1], ['PROCESSING', 0.2, 'SYSTEM'], ['CREDITED', 0.4], ['COMPLETED', 0.5]];
        case 'PROCESSING':
          return [['CREATED', 0], ['FEE_DISPLAYED', 0.05], ['DEBITED', 0.1], ['PROCESSING', 0.2, 'SYSTEM']];
        case 'PENDING':
          return [['CREATED', 0], ['FEE_DISPLAYED', 0.05], ['PENDING', 0.1]];
        case 'CANCELLED':
          return [['CREATED', 0], ['FEE_DISPLAYED', 0.05], ['PENDING', 0.1], ['CANCELLED', 1]];
        case 'FAILED':
          return [['CREATED', 0], ['FEE_DISPLAYED', 0.05], ['FAILED', 0.2, 'SYSTEM']];
        default:
          return [['CREATED', 0]];
      }
    case 'WALLET_TOPUP':
      switch (status) {
        case 'COMPLETED':
          return [['CREATED', 0], ['PENDING', 0.2], ['PROCESSING', 0.5, 'SYSTEM'], ['PROVIDER_CONFIRMED', 1, 'PROVIDER'], ['CREDITED', 1.2], ['COMPLETED', 1.3]];
        case 'FAILED':
          return [['CREATED', 0], ['PENDING', 0.2], ['PROVIDER_FAILED', 1, 'PROVIDER'], ['FAILED', 1.1, 'SYSTEM']];
        case 'PROCESSING':
          return [['CREATED', 0], ['PENDING', 0.2], ['PROCESSING', 0.5, 'SYSTEM']];
        default:
          return [['CREATED', 0], ['PENDING', 0.2]];
      }
    case 'MERCHANT_PAYMENT':
    case 'SUBSCRIPTION_PAYMENT':
      switch (status) {
        case 'COMPLETED':
          return [['CREATED', 0], ['DEBITED', 0.1], ['SENT_TO_PROVIDER', 0.2, 'SYSTEM'], ['PROVIDER_CONFIRMED', 0.5, 'PROVIDER'], ['COMPLETED', 0.6]];
        case 'FAILED':
          return [['CREATED', 0], ['SENT_TO_PROVIDER', 0.2, 'SYSTEM'], ['PROVIDER_FAILED', 0.4, 'PROVIDER'], ['FAILED', 0.5, 'SYSTEM']];
        case 'PROCESSING':
          return [['CREATED', 0], ['DEBITED', 0.1], ['SENT_TO_PROVIDER', 0.2, 'SYSTEM'], ['PROCESSING', 0.3, 'SYSTEM']];
        case 'PENDING':
          return [['CREATED', 0], ['PENDING', 0.1]];
        default:
          return [['CREATED', 0]];
      }
    case 'REFUND':
      switch (status) {
        case 'COMPLETED':
          return [['REFUND_REQUESTED', 0], ['REFUND_APPROVED', 1440], ['REFUND_PROCESSING', 1500, 'SYSTEM'], ['REFUND_COMPLETED', 8640, 'PROVIDER'], ['CREDITED', 8641], ['COMPLETED', 8642]];
        default:
          return [['REFUND_REQUESTED', 0], ['REFUND_APPROVED', 1440], ['REFUND_PROCESSING', 1500, 'SYSTEM']];
      }
  }
}

export const walletParty = (c: Customer): Party => ({ name: c.name, identifier: c.walletId });
export const merchantParty = (m: Merchant): Party => ({ name: { en: m.name, ar: m.name }, identifier: m.id });
export const cardTopupParty: Party = {
  name: { en: 'Card top-up (simulated)', ar: 'شحن بالبطاقة (محاكاة)' },
  identifier: 'PRV-CARD',
};

export function refFor(id: string): { reference: string; providerReference: string } {
  const n = parseInt(id.replace(/\D/g, ''), 10) || 0;
  return {
    reference: `PFR-${String(480000 + n * 37).slice(0, 6)}`,
    providerReference: `PRV-${String(100000 + ((n * 7919) % 900000)).padStart(6, '0')}`,
  };
}

export interface TxSpec {
  id: string;
  customer: Customer;
  type: TransactionType;
  amount: number;
  status: TransactionStatus;
  createdAt: string;
  direction?: 'IN' | 'OUT';
  merchant?: Merchant;
  counterparty?: Party;
  fee?: number;
  providerStatus?: Transaction['providerStatus'];
  refundStatus?: Transaction['refundStatus'];
  relatedTransactionId?: string;
  events?: TxEvent[];
  sequence?: EventSeq;
}

export function makeTx(s: TxSpec): Transaction {
  const direction = s.direction ?? (s.type === 'WALLET_TOPUP' || s.type === 'REFUND' ? 'IN' : 'OUT');
  const fee = s.fee ?? (s.type === 'WALLET_TRANSFER' && s.status !== 'FAILED' && s.status !== 'CANCELLED' && direction === 'OUT' ? 0.5 : 0);
  const events = s.events ?? buildEvents(s.id, s.createdAt, s.sequence ?? defaultSequence(s.type, s.status));
  const me = walletParty(s.customer);
  const other = s.merchant ? merchantParty(s.merchant) : s.counterparty;
  let sender: Party | undefined;
  let recipient: Party | undefined;
  if (s.type === 'WALLET_TOPUP') {
    sender = cardTopupParty;
    recipient = me;
  } else if (s.type === 'REFUND') {
    sender = other;
    recipient = me;
  } else if (direction === 'IN') {
    sender = other;
    recipient = me;
  } else {
    sender = me;
    recipient = other;
  }
  const { reference, providerReference } = refFor(s.id);
  const hasProvider = s.type !== 'WALLET_TRANSFER';
  const providerStatus =
    s.providerStatus ??
    (hasProvider ? (s.status === 'COMPLETED' ? 'CONFIRMED' : s.status === 'FAILED' ? 'FAILED' : 'UNCONFIRMED') : undefined);
  return {
    id: s.id,
    customerId: s.customer.id,
    type: s.type,
    direction,
    amount: s.amount,
    fee,
    currency: 'USD',
    status: s.status,
    createdAt: s.createdAt,
    updatedAt: events.length ? events[events.length - 1].at : s.createdAt,
    sender,
    recipient,
    merchantId: s.merchant?.id,
    reference,
    providerReference: hasProvider ? providerReference : undefined,
    providerStatus,
    refundStatus: s.refundStatus,
    relatedTransactionId: s.relatedTransactionId,
    events,
  };
}
