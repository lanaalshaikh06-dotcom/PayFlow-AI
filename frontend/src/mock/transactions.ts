import type { Customer, Transaction } from '@/types/domain';
import { addMs, ago, DAY, MIN } from '@/utils/time';
import { merchantById } from './merchants';
import { buildEvents, makeTx, walletParty, type EventSeq } from './txFactory';

/** Local-time instant `daysAgo` days back at hh:mm. */
function atLocal(daysAgo: number, hh: number, mm: number): string {
  const d = new Date(Date.now() - daysAgo * DAY);
  d.setHours(hh, mm, 0, 0);
  return d.toISOString();
}

export function createShowcaseTransactions(customers: Customer[]): Transaction[] {
  const C = (id: string) => customers.find((c) => c.id === id)!;
  const layla = C('CUS-1001');
  const omar = C('CUS-1002');
  const nour = C('CUS-1003');
  const daniel = C('CUS-1004');
  const maya = C('CUS-1005');
  const khaled = C('CUS-1006');
  const M = (id: string) => merchantById(id)!;

  // --- TX-1003: delayed wallet transfer (processing for 2h, beyond the 30 minute threshold)
  const t1003At = ago({ hours: 2 });
  const tx1003 = makeTx({
    id: 'TX-1003',
    customer: layla,
    type: 'WALLET_TRANSFER',
    amount: 150,
    fee: 0.5,
    status: 'PROCESSING',
    createdAt: t1003At,
    counterparty: walletParty(omar),
    providerStatus: 'UNCONFIRMED',
    events: buildEvents('TX-1003', t1003At, [
      ['CREATED', 0],
      ['FEE_DISPLAYED', 0.05],
      ['DEBITED', 0.1],
      ['PROCESSING', 0.3, 'SYSTEM'],
      ['SENT_TO_PROVIDER', 0.6, 'SYSTEM'],
    ]),
  });
  tx1003.providerReference = 'PRV-310442';

  // --- TX-1004 / TX-1005: suspected duplicate subscription charge, one minute apart
  const dupAt = ago({ days: 3, hours: 2 });
  const tx1004 = makeTx({ id: 'TX-1004', customer: layla, type: 'SUBSCRIPTION_PAYMENT', amount: 12.99, status: 'COMPLETED', createdAt: dupAt, merchant: M('M-01') });
  const tx1005 = makeTx({ id: 'TX-1005', customer: layla, type: 'SUBSCRIPTION_PAYMENT', amount: 12.99, status: 'COMPLETED', createdAt: addMs(dupAt, MIN), merchant: M('M-01') });

  // --- TX-1006 / TX-1007: refund taking longer than 10 business days after approval
  const t1006At = ago({ days: 25 });
  const tx1006 = makeTx({ id: 'TX-1006', customer: layla, type: 'MERCHANT_PAYMENT', amount: 89, status: 'COMPLETED', createdAt: t1006At, merchant: M('M-04') });
  const t1007At = ago({ days: 18 });
  const tx1007 = makeTx({
    id: 'TX-1007',
    customer: layla,
    type: 'REFUND',
    amount: 89,
    status: 'PROCESSING',
    createdAt: t1007At,
    merchant: M('M-04'),
    refundStatus: 'PROCESSING',
    relatedTransactionId: 'TX-1006',
    providerStatus: 'UNCONFIRMED',
    events: buildEvents('TX-1007', t1007At, [
      ['REFUND_REQUESTED', 0],
      ['REFUND_APPROVED', 2 * 1440],
      ['REFUND_PROCESSING', 2 * 1440 + 30, 'SYSTEM'],
    ]),
  });

  // --- TX-1008 / TX-1009: subscription charged after a recorded cancellation, later refunded
  const t1008At = ago({ days: 6 });
  const tx1008 = makeTx({
    id: 'TX-1008',
    customer: layla,
    type: 'SUBSCRIPTION_PAYMENT',
    amount: 29,
    status: 'COMPLETED',
    createdAt: t1008At,
    merchant: M('M-02'),
    events: buildEvents('TX-1008', t1008At, [
      ['SUBSCRIPTION_CANCELLED', -4 * 1440, 'PROVIDER'],
      ['CREATED', 0],
      ['DEBITED', 0.1],
      ['SENT_TO_PROVIDER', 0.2, 'SYSTEM'],
      ['PROVIDER_CONFIRMED', 0.5, 'PROVIDER'],
      ['COMPLETED', 0.6],
    ]),
  });
  const t1009At = ago({ days: 5 });
  const tx1009 = makeTx({
    id: 'TX-1009',
    customer: layla,
    type: 'REFUND',
    amount: 29,
    status: 'COMPLETED',
    createdAt: t1009At,
    merchant: M('M-02'),
    refundStatus: 'COMPLETED',
    relatedTransactionId: 'TX-1008',
    providerStatus: 'CONFIRMED',
    events: buildEvents('TX-1009', t1009At, [
      ['REFUND_REQUESTED', 0],
      ['REFUND_APPROVED', 600],
      ['REFUND_PROCESSING', 640, 'SYSTEM'],
      ['REFUND_COMPLETED', 2900, 'PROVIDER'],
      ['CREDITED', 2901],
      ['COMPLETED', 2902],
    ]),
  });

  // --- TX-1017: failed after debit with no reversal event
  const t1017At = ago({ days: 2 });
  const tx1017 = makeTx({
    id: 'TX-1017',
    customer: layla,
    type: 'SUBSCRIPTION_PAYMENT',
    amount: 49,
    status: 'FAILED',
    createdAt: t1017At,
    merchant: M('M-03'),
    events: buildEvents('TX-1017', t1017At, [
      ['CREATED', 0],
      ['DEBITED', 0.1],
      ['SENT_TO_PROVIDER', 0.2, 'SYSTEM'],
      ['PROVIDER_FAILED', 0.5, 'PROVIDER'],
      ['FAILED', 0.6, 'SYSTEM'],
    ]),
  });

  // --- TX-1018: internal COMPLETED, provider says FAILED
  const t1018At = ago({ days: 1, hours: 1 });
  const tx1018 = makeTx({
    id: 'TX-1018',
    customer: layla,
    type: 'MERCHANT_PAYMENT',
    amount: 12.6,
    status: 'COMPLETED',
    createdAt: t1018At,
    merchant: M('M-06'),
    providerStatus: 'FAILED',
    events: buildEvents('TX-1018', t1018At, [
      ['CREATED', 0],
      ['DEBITED', 0.1],
      ['SENT_TO_PROVIDER', 0.2, 'SYSTEM'],
      ['PROVIDER_FAILED', 0.4, 'PROVIDER'],
      ['COMPLETED', 0.6],
    ]),
  });

  // --- Other showcase customers
  const t1021At = atLocal(2, 3, 12);
  const tx1021 = makeTx({ id: 'TX-1021', customer: daniel, type: 'MERCHANT_PAYMENT', amount: 480, status: 'COMPLETED', createdAt: t1021At, merchant: M('M-07') });
  const t1022At = ago({ days: 1, hours: 3 });
  const tx1022 = makeTx({
    id: 'TX-1022',
    customer: maya,
    type: 'WALLET_TRANSFER',
    amount: 650,
    fee: 0,
    status: 'FAILED',
    createdAt: t1022At,
    counterparty: walletParty(nour),
    events: buildEvents('TX-1022', t1022At, [
      ['CREATED', 0],
      ['LIMIT_CHECK_FAILED', 0.1, 'SYSTEM'],
      ['FAILED', 0.2, 'SYSTEM'],
    ]),
  });
  const wrongRecipient = { name: { en: 'Hassan Karim', ar: 'حسان كريم' }, identifier: 'WAL-100999' };
  const tx1023 = makeTx({ id: 'TX-1023', customer: khaled, type: 'WALLET_TRANSFER', amount: 120, status: 'COMPLETED', createdAt: ago({ days: 3 }), counterparty: wrongRecipient });

  // TX-1020/1031 duplicate QuickBite charge for CUS-1003
  const dup2At = ago({ days: 1, hours: 5 });
  const tx1020 = makeTx({ id: 'TX-1020', customer: nour, type: 'MERCHANT_PAYMENT', amount: 18, status: 'COMPLETED', createdAt: dup2At, merchant: M('M-05') });
  const tx1031 = makeTx({ id: 'TX-1031', customer: nour, type: 'MERCHANT_PAYMENT', amount: 18, status: 'COMPLETED', createdAt: addMs(dup2At, MIN), merchant: M('M-05') });

  const t1026At = ago({ days: 4 });
  const reversedSeq: EventSeq = [['CREATED', 0], ['DEBITED', 0.1], ['SENT_TO_PROVIDER', 0.2, 'SYSTEM'], ['PROVIDER_FAILED', 0.4, 'PROVIDER'], ['FAILED', 0.5, 'SYSTEM'], ['REVERSAL_INITIATED', 1, 'SYSTEM'], ['REVERSED', 3, 'INTERNAL']];
  const tx1026 = makeTx({ id: 'TX-1026', customer: khaled, type: 'MERCHANT_PAYMENT', amount: 5.5, status: 'FAILED', createdAt: t1026At, merchant: M('M-06'), sequence: reversedSeq });

  const tx1033At = ago({ minutes: 50 });
  const tx1033 = makeTx({ id: 'TX-1033', customer: omar, type: 'WALLET_TRANSFER', amount: 90, status: 'PROCESSING', createdAt: tx1033At, counterparty: walletParty(nour) });

  return [
    makeTx({ id: 'TX-1001', customer: layla, type: 'WALLET_TOPUP', amount: 300, status: 'COMPLETED', createdAt: ago({ days: 28 }) }),
    makeTx({ id: 'TX-1002', customer: layla, type: 'MERCHANT_PAYMENT', amount: 24.9, status: 'COMPLETED', createdAt: ago({ days: 9 }), merchant: M('M-05') }),
    tx1003,
    tx1004,
    tx1005,
    tx1006,
    tx1007,
    tx1008,
    tx1009,
    makeTx({ id: 'TX-1010', customer: layla, type: 'MERCHANT_PAYMENT', amount: 15, status: 'FAILED', createdAt: ago({ days: 12 }), merchant: M('M-07') }),
    makeTx({ id: 'TX-1011', customer: layla, type: 'WALLET_TRANSFER', amount: 60, fee: 0.5, status: 'COMPLETED', createdAt: ago({ days: 14 }), counterparty: walletParty(nour) }),
    makeTx({ id: 'TX-1012', customer: layla, type: 'WALLET_TOPUP', amount: 200, status: 'COMPLETED', createdAt: ago({ days: 20 }) }),
    makeTx({ id: 'TX-1013', customer: layla, type: 'WALLET_TRANSFER', amount: 45, fee: 0, direction: 'IN', status: 'COMPLETED', createdAt: ago({ days: 5 }), counterparty: walletParty(daniel) }),
    makeTx({ id: 'TX-1014', customer: layla, type: 'MERCHANT_PAYMENT', amount: 8.4, status: 'COMPLETED', createdAt: ago({ days: 4 }), merchant: M('M-06') }),
    makeTx({ id: 'TX-1015', customer: layla, type: 'WALLET_TRANSFER', amount: 40, fee: 0, status: 'CANCELLED', createdAt: ago({ days: 7 }), counterparty: walletParty(omar) }),
    makeTx({ id: 'TX-1016', customer: layla, type: 'MERCHANT_PAYMENT', amount: 31.2, status: 'PENDING', createdAt: ago({ minutes: 1 }), merchant: M('M-05') }),
    tx1017,
    tx1018,
    makeTx({ id: 'TX-1019', customer: omar, type: 'WALLET_TOPUP', amount: 100, status: 'COMPLETED', createdAt: ago({ days: 2 }) }),
    tx1020,
    tx1021,
    tx1022,
    tx1023,
    makeTx({ id: 'TX-1024', customer: maya, type: 'MERCHANT_PAYMENT', amount: 56, status: 'COMPLETED', createdAt: ago({ days: 4 }), merchant: M('M-04') }),
    makeTx({ id: 'TX-1025', customer: nour, type: 'WALLET_TOPUP', amount: 250, status: 'COMPLETED', createdAt: ago({ days: 6 }) }),
    tx1026,
    makeTx({ id: 'TX-1027', customer: omar, type: 'SUBSCRIPTION_PAYMENT', amount: 12.99, status: 'COMPLETED', createdAt: ago({ days: 4 }), merchant: M('M-01') }),
    makeTx({ id: 'TX-1028', customer: maya, type: 'WALLET_TRANSFER', amount: 75, fee: 0.5, status: 'COMPLETED', createdAt: ago({ days: 8 }), counterparty: walletParty(nour) }),
    makeTx({ id: 'TX-1029', customer: daniel, type: 'SUBSCRIPTION_PAYMENT', amount: 29, status: 'COMPLETED', createdAt: ago({ days: 5 }), merchant: M('M-02') }),
    makeTx({ id: 'TX-1030', customer: nour, type: 'REFUND', amount: 40, status: 'COMPLETED', createdAt: ago({ days: 22 }), merchant: M('M-04'), refundStatus: 'COMPLETED' }),
    tx1031,
    makeTx({ id: 'TX-1032', customer: daniel, type: 'WALLET_TOPUP', amount: 500, status: 'COMPLETED', createdAt: ago({ days: 9 }) }),
    tx1033,
  ];
}
