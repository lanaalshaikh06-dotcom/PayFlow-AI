import type {
  Complaint,
  ComplaintCategory,
  ComplaintStatus,
  Customer,
  EscalationTeam,
  Lang,
  Merchant,
  Transaction,
  TransactionStatus,
  TransactionType,
} from '@/types/domain';
import { addMs, ago, DAY, HOUR, MIN, now } from '@/utils/time';
import { between, mulberry32, pick, weighted } from '@/utils/random';
import { merchants } from './merchants';
import { buildEvents, makeTx, refFor, walletParty } from './txFactory';
import { makeComplaint, PRIORITY_BY_CATEGORY, S, type ComplaintSpec, type Step } from './complaints';

const NAMES: Array<[string, string, string, string]> = [
  ['Yusuf', 'Khalil', 'يوسف', 'خليل'],
  ['Hana', 'Barakat', 'هناء', 'بركات'],
  ['Samir', 'Dabbas', 'سمير', 'دباس'],
  ['Rim', 'Nasrallah', 'ريم', 'نصر الله'],
  ['Fadi', 'Mansour', 'فادي', 'منصور'],
  ['Dina', 'Shaheen', 'دينا', 'شاهين'],
  ['Karim', 'Abboud', 'كريم', 'عبود'],
  ['Salma', 'Idris', 'سلمى', 'إدريس'],
  ['Tamer', 'Jaber', 'تامر', 'جابر'],
  ['Leen', 'Azzam', 'لين', 'عزام'],
  ['Bilal', 'Kassem', 'بلال', 'قاسم'],
  ['Aya', 'Zureik', 'آية', 'زريق'],
  ['Hadi', 'Sleiman', 'هادي', 'سليمان'],
  ['Mona', 'Rashid', 'منى', 'راشد'],
  ['Zaid', 'Qasem', 'زيد', 'قاسم'],
  ['Reem', 'Tawil', 'ريم', 'طويل'],
  ['Ali', 'Hijazi', 'علي', 'حجازي'],
  ['Jana', 'Fakhoury', 'جنى', 'فخوري'],
  ['Walid', 'Saad', 'وليد', 'سعد'],
  ['Noor', 'Abdallah', 'نور', 'عبد الله'],
  ['Emma', 'Clarke', 'إيما', 'كلارك'],
  ['Lucas', 'Bennett', 'لوكاس', 'بينيت'],
  ['Sophie', 'Turner', 'صوفي', 'تيرنر'],
  ['Ryan', 'Walker', 'رايان', 'ووكر'],
];
const CITIES: Array<{ en: string; ar: string }> = [
  { en: 'Amman', ar: 'عمّان' },
  { en: 'Cairo', ar: 'القاهرة' },
  { en: 'Dubai', ar: 'دبي' },
  { en: 'Riyadh', ar: 'الرياض' },
  { en: 'Beirut', ar: 'بيروت' },
];

const TEMPLATES: Record<ComplaintCategory, Array<{ en: string; ar: string }>> = {
  DELAYED_TRANSFER: [
    { en: "I sent ${amt} to a friend and the money was deducted from my wallet, but it hasn't arrived.", ar: 'حوّلت {amt} دولارًا إلى صديق وتم خصم المبلغ من محفظتي لكنه لم يصل.' },
    { en: 'My transfer {tx} is still processing after more than an hour. The recipient has not received the money.', ar: 'ما زال التحويل {tx} قيد المعالجة بعد أكثر من ساعة والمستلم لم يستلم المبلغ.' },
    { en: "The transfer of ${amt} hasn't arrived yet and its status has not changed.", ar: 'لم يصل التحويل البالغ {amt} دولارًا بعد ولم تتغير حالته.' },
  ],
  DUPLICATE_CHARGE: [
    { en: 'I was charged twice by {m} for the same payment of ${amt}.', ar: 'تم خصم مبلغ {amt} دولارًا مرتين من {m} للدفعة نفسها.' },
    { en: 'There are two identical charges from {m} on my account ({tx} is a duplicate).', ar: 'هناك خصمان متطابقان من {m} في حسابي ({tx} مكرر).' },
    { en: '{m} deducted ${amt} double for one renewal.', ar: 'خصم {m} مبلغ {amt} دولارًا بشكل مضاعف لتجديد واحد.' },
  ],
  UNAUTHORIZED_TRANSACTION: [
    { en: "I didn't make the payment of ${amt} to {m}. I don't recognize this transaction.", ar: 'لم أقم بالدفع بقيمة {amt} دولارًا إلى {m}. لا أعرف هذه المعاملة.' },
    { en: 'An unauthorized payment ({tx}) was taken from my wallet.', ar: 'تم سحب دفعة غير مصرح بها ({tx}) من محفظتي.' },
    { en: 'This charge from {m} is not me. Please check my account.', ar: 'هذا الخصم من {m} لم أقم به. أرجو فحص حسابي.' },
  ],
  FAILED_PAYMENT: [
    { en: "My payment to {m} failed and I want to confirm I wasn't charged ${amt}.", ar: 'فشلت دفعتي إلى {m} وأريد التأكد من أنه لم يتم خصم {amt} دولارًا.' },
    { en: 'The payment {tx} was declined and the app shows an error.', ar: 'تم رفض الدفعة {tx} ويظهر التطبيق رسالة خطأ.' },
    { en: 'My payment to {m} keeps failing.', ar: 'تفشل دفعتي إلى {m} باستمرار.' },
  ],
  MISSING_REFUND: [
    { en: 'My refund of ${amt} from {m} was approved but the money never showed up in my wallet.', ar: 'تمت الموافقة على استرداد {amt} دولارًا من {m} لكن المبلغ لم يظهر في محفظتي.' },
    { en: "I'm still waiting for my refund ({tx}) from {m}. It has been over two weeks.", ar: 'ما زلت أنتظر الاسترداد ({tx}) من {m}. مرّ أكثر من أسبوعين.' },
    { en: 'Where is my money back for the returned order from {m}? Refund of ${amt}.', ar: 'أين استرجاع أموالي عن الطلب المُرجَع من {m}؟ استرداد بقيمة {amt} دولارًا.' },
  ],
  INCORRECT_RECIPIENT: [
    { en: 'I sent ${amt} to the wrong person by mistake. Please help me recover it.', ar: 'أرسلت {amt} دولارًا إلى الشخص الخطأ بالخطأ. أرجو مساعدتي في استرجاعه.' },
    { en: 'I entered the wrong recipient wallet for transfer {tx}.', ar: 'أدخلت محفظة مستلم خاطئ للتحويل {tx}.' },
    { en: 'My transfer went to the wrong recipient. I typed one digit incorrectly.', ar: 'ذهب تحويلي إلى مستلم خاطئ. أخطأت في كتابة رقم واحد.' },
  ],
  UNEXPECTED_SUBSCRIPTION_CHARGE: [
    { en: '{m} charged ${amt} for a subscription I cancelled.', ar: 'خصمت {m} مبلغ {amt} دولارًا لاشتراك قمت بإلغائه.' },
    { en: 'My subscription renewal with {m} was charged after I had cancelled it ({tx}).', ar: 'تم خصم تجديد اشتراكي لدى {m} بعد أن ألغيته ({tx}).' },
    { en: 'The {m} subscription renews every month and I was charged ${amt} again.', ar: 'يتجدد اشتراك {m} كل شهر وتم خصم {amt} دولارًا مرة أخرى.' },
  ],
  ACCOUNT_ACCESS: [
    { en: "I can't log in to my account and the reset code never arrives.", ar: 'لا أستطيع تسجيل الدخول إلى حسابي ولا يصلني رمز إعادة التعيين.' },
    { en: 'My account is locked after several login attempts.', ar: 'حسابي مقفل بعد عدة محاولات لتسجيل الدخول.' },
    { en: 'I lost access to my account after changing my phone.', ar: 'فقدت الوصول إلى حسابي بعد تغيير هاتفي.' },
  ],
  UNEXPECTED_FEE: [
    { en: "I was charged an extra fee on my transfer {tx} that I didn't expect.", ar: 'تم خصم رسوم إضافية على تحويلي {tx} لم أكن أتوقعها.' },
    { en: 'Why is there a fee on a ${amt} transfer?', ar: 'لماذا توجد رسوم على تحويل بقيمة {amt} دولارًا؟' },
    { en: 'The fee shown on my last transfer looks wrong.', ar: 'تبدو الرسوم المعروضة على آخر تحويل لي غير صحيحة.' },
  ],
  OTHER: [
    { en: "I'd like to understand how to raise my wallet limits.", ar: 'أرغب في معرفة كيفية رفع حدود محفظتي.' },
    { en: 'The app is slow when I open my transaction history.', ar: 'التطبيق بطيء عند فتح سجل معاملاتي.' },
    { en: 'Can you explain how the complaint process works?', ar: 'هل يمكنكم شرح كيفية سير عملية الشكاوى؟' },
  ],
};

const BASE_WEIGHTS: Array<{ v: ComplaintCategory; w: number }> = [
  { v: 'DELAYED_TRANSFER', w: 10 },
  { v: 'DUPLICATE_CHARGE', w: 12 },
  { v: 'UNAUTHORIZED_TRANSACTION', w: 3 },
  { v: 'FAILED_PAYMENT', w: 10 },
  { v: 'MISSING_REFUND', w: 9 },
  { v: 'INCORRECT_RECIPIENT', w: 4 },
  { v: 'UNEXPECTED_SUBSCRIPTION_CHARGE', w: 9 },
  { v: 'ACCOUNT_ACCESS', w: 5 },
  { v: 'UNEXPECTED_FEE', w: 6 },
  { v: 'OTHER', w: 5 },
];

const M = (id: string): Merchant => merchants.find((m) => m.id === id)!;
const SUBSCRIPTION_MERCHANTS = new Set(['M-01', 'M-02', 'M-03']);

interface Plan {
  category: ComplaintCategory;
  daysAgo: number;
  merchantId?: string;
}

function pickMerchant(rnd: () => number, category: ComplaintCategory): Merchant {
  const r = rnd();
  if (category === 'DUPLICATE_CHARGE') return r < 0.65 ? M('M-01') : pick(rnd, merchants);
  if (category === 'UNEXPECTED_SUBSCRIPTION_CHARGE') return r < 0.6 ? M('M-02') : pick(rnd, [M('M-01'), M('M-03')]);
  if (category === 'MISSING_REFUND') return r < 0.65 ? M('M-04') : pick(rnd, merchants);
  return pick(rnd, merchants);
}

function amountFor(rnd: () => number, m?: Merchant): number {
  if (!m) return pick(rnd, [20, 35, 50, 75, 100, 150, 200, 250]);
  switch (m.id) {
    case 'M-01':
      return 12.99;
    case 'M-02':
      return 29;
    case 'M-03':
      return 49;
    case 'M-04':
      return Math.round(between(rnd, 20, 120));
    case 'M-05':
      return Math.round(between(rnd, 10, 40) * 100) / 100;
    case 'M-06':
      return Math.round(between(rnd, 4, 20) * 100) / 100;
    default:
      return Math.round(between(rnd, 5, 60));
  }
}

function merchantTxType(m: Merchant): TransactionType {
  return SUBSCRIPTION_MERCHANTS.has(m.id) ? 'SUBSCRIPTION_PAYMENT' : 'MERCHANT_PAYMENT';
}

export interface GeneratedHistory {
  customers: Customer[];
  transactions: Transaction[];
  complaints: Complaint[];
}

export function generateHistory(base: number = now()): GeneratedHistory {
  const rnd = mulberry32(20261122);
  const customers: Customer[] = NAMES.map(([fe, le, fa, la], i) => {
    const city = CITIES[i % CITIES.length];
    return {
      id: `CUS-${2001 + i}`,
      name: { en: `${fe} ${le}`, ar: `${fa} ${la}` },
      email: `${fe}.${le}@example.com`.toLowerCase(),
      phone: `+000 555 02${String(i + 1).padStart(2, '0')}`,
      walletId: `WAL-${200100 + i}`,
      balance: Math.round(between(rnd, 40, 1800) * 100) / 100,
      kycVerified: true,
      joinedAt: ago({ days: Math.round(between(rnd, 90, 700)) }, base),
      city,
      preferredLanguage: i % 3 === 0 ? 'en' : 'ar',
    } satisfies Customer;
  });

  // ---- Complaint plan with a built-in story (spike in delayed transfers, concentrations by merchant)
  const plans: Plan[] = [];
  for (let i = 0; i < 8; i++) plans.push({ category: 'DELAYED_TRANSFER', daysAgo: between(rnd, 0.6, 13) });
  for (let i = 0; i < 4; i++) plans.push({ category: 'DUPLICATE_CHARGE', daysAgo: between(rnd, 1.5, 24), merchantId: 'M-01' });
  for (let i = 0; i < 3; i++) plans.push({ category: 'UNEXPECTED_SUBSCRIPTION_CHARGE', daysAgo: between(rnd, 2, 25), merchantId: 'M-02' });
  for (let i = 0; i < 3; i++) plans.push({ category: 'MISSING_REFUND', daysAgo: between(rnd, 2, 25), merchantId: 'M-04' });
  for (let i = 0; i < 2; i++) plans.push({ category: 'UNAUTHORIZED_TRANSACTION', daysAgo: between(rnd, 3, 40) });
  while (plans.length < 90) {
    plans.push({ category: weighted(rnd, BASE_WEIGHTS), daysAgo: between(rnd, 0.3, 83) });
  }

  interface TempComplaint {
    plan: Plan;
    customer: Customer;
    createdAt: string;
    tempTx?: string;
    status: ComplaintStatus;
    lang: Lang;
    templateIndex: number;
    amount: number;
    merchant?: Merchant;
    resolvedAfterMin?: number;
    closed: boolean;
    assignee?: string;
    escalatedTo?: EscalationTeam;
  }

  const temps: TempComplaint[] = [];
  const txs: Transaction[] = [];
  let tempCounter = 0;
  const tempTxId = () => `TMP-${++tempCounter}`;

  const allCustomers = customers;
  const otherCustomer = (c: Customer) => pick(rnd, allCustomers.filter((x) => x.id !== c.id));

  for (const plan of plans) {
    const customer = pick(rnd, allCustomers);
    const createdMs = base - plan.daysAgo * DAY;
    const createdAt = new Date(createdMs).toISOString();
    const ageDays = plan.daysAgo;
    const cat = plan.category;

    // duration in hours for resolution
    const durationHours =
      PRIORITY_BY_CATEGORY[cat] === 'P1_CRITICAL' ? between(rnd, 12, 48) : cat === 'MISSING_REFUND' ? between(rnd, 120, 216) : between(rnd, 24, 120);
    const canResolve = ageDays * 24 > durationHours + 1;
    const wantsResolved = canResolve && rnd() < (ageDays > 14 ? 0.88 : 0.35);
    let status: ComplaintStatus;
    let closed = false;
    if (wantsResolved) {
      closed = ageDays * 24 > durationHours + 72 && rnd() < 0.35;
      status = closed ? 'CLOSED' : 'RESOLVED';
    } else {
      status = ageDays < 3 && rnd() < 0.3 ? 'NEW' : weighted<ComplaintStatus>(rnd, [
        { v: 'ASSIGNED', w: 3 },
        { v: 'UNDER_INVESTIGATION', w: 5 },
        { v: 'AWAITING_INFORMATION', w: 2 },
      ]);
    }
    const resolved = status === 'RESOLVED' || status === 'CLOSED';

    // transaction(s)
    let tempTx: string | undefined;
    let merchant: Merchant | undefined;
    let amount = 0;
    if (cat === 'DELAYED_TRANSFER' || cat === 'INCORRECT_RECIPIENT' || cat === 'UNEXPECTED_FEE') {
      amount = amountFor(rnd);
      const txCreated = new Date(createdMs - between(rnd, 35, 140) * MIN).toISOString();
      const stuck = cat === 'DELAYED_TRANSFER' && !resolved;
      tempTx = tempTxId();
      txs.push(makeTx({ id: tempTx, customer, type: 'WALLET_TRANSFER', amount, status: stuck ? 'PROCESSING' : 'COMPLETED', createdAt: txCreated, counterparty: walletParty(otherCustomer(customer)) }));
    } else if (cat === 'DUPLICATE_CHARGE') {
      merchant = plan.merchantId ? M(plan.merchantId) : pickMerchant(rnd, cat);
      amount = amountFor(rnd, merchant);
      const txCreated = createdMs - between(rnd, 3, 40) * HOUR;
      const type = merchantTxType(merchant);
      const first = tempTxId();
      txs.push(makeTx({ id: first, customer, type, amount, status: 'COMPLETED', createdAt: new Date(txCreated).toISOString(), merchant }));
      tempTx = tempTxId();
      txs.push(makeTx({ id: tempTx, customer, type, amount, status: 'COMPLETED', createdAt: new Date(txCreated + MIN).toISOString(), merchant }));
    } else if (cat === 'UNAUTHORIZED_TRANSACTION' || cat === 'FAILED_PAYMENT') {
      merchant = pickMerchant(rnd, cat);
      amount = cat === 'UNAUTHORIZED_TRANSACTION' ? Math.round(between(rnd, 40, 300)) : amountFor(rnd, merchant);
      tempTx = tempTxId();
      txs.push(makeTx({ id: tempTx, customer, type: merchantTxType(merchant), amount, status: cat === 'FAILED_PAYMENT' ? 'FAILED' : 'COMPLETED', createdAt: new Date(createdMs - between(rnd, 2, 30) * HOUR).toISOString(), merchant }));
    } else if (cat === 'UNEXPECTED_SUBSCRIPTION_CHARGE') {
      merchant = plan.merchantId ? M(plan.merchantId) : pickMerchant(rnd, cat);
      amount = amountFor(rnd, merchant);
      tempTx = tempTxId();
      txs.push(makeTx({ id: tempTx, customer, type: 'SUBSCRIPTION_PAYMENT', amount, status: 'COMPLETED', createdAt: new Date(createdMs - between(rnd, 5, 60) * HOUR).toISOString(), merchant }));
    } else if (cat === 'MISSING_REFUND') {
      merchant = plan.merchantId ? M(plan.merchantId) : pickMerchant(rnd, cat);
      amount = amountFor(rnd, merchant);
      tempTx = tempTxId();
      const rCreated = new Date(createdMs - 18 * DAY).toISOString();
      txs.push(
        makeTx({
          id: tempTx,
          customer,
          type: 'REFUND',
          amount,
          status: resolved ? 'COMPLETED' : 'PROCESSING',
          refundStatus: resolved ? 'COMPLETED' : 'PROCESSING',
          createdAt: rCreated,
          merchant,
          events: buildEvents(
            tempTx,
            rCreated,
            resolved
              ? [['REFUND_REQUESTED', 0], ['REFUND_APPROVED', 2 * 1440], ['REFUND_PROCESSING', 2 * 1440 + 30, 'SYSTEM'], ['REFUND_COMPLETED', 19 * 1440, 'PROVIDER'], ['CREDITED', 19 * 1440 + 1], ['COMPLETED', 19 * 1440 + 2]]
              : [['REFUND_REQUESTED', 0], ['REFUND_APPROVED', 2 * 1440], ['REFUND_PROCESSING', 2 * 1440 + 30, 'SYSTEM']],
          ),
        }),
      );
    }

    // assignment / escalation
    let assignee: string | undefined;
    let escalatedTo: EscalationTeam | undefined;
    if (status !== 'NEW') {
      if (cat === 'UNAUTHORIZED_TRANSACTION' || cat === 'ACCOUNT_ACCESS') {
        assignee = 'EMP-05';
        escalatedTo = 'SECURITY';
      } else if (cat === 'DELAYED_TRANSFER' || cat === 'DUPLICATE_CHARGE' || cat === 'MISSING_REFUND' || cat === 'INCORRECT_RECIPIENT') {
        if (rnd() < 0.55) {
          assignee = pick(rnd, ['EMP-03', 'EMP-04']);
          escalatedTo = cat === 'INCORRECT_RECIPIENT' ? 'DISPUTES' : 'PAYMENT_OPERATIONS';
        } else assignee = pick(rnd, ['EMP-01', 'EMP-02', 'EMP-06']);
      } else assignee = pick(rnd, ['EMP-01', 'EMP-02', 'EMP-06']);
    }

    temps.push({
      plan,
      customer,
      createdAt,
      tempTx,
      status,
      lang: rnd() < 0.55 ? 'ar' : 'en',
      templateIndex: Math.floor(rnd() * 3),
      amount,
      merchant,
      resolvedAfterMin: resolved ? Math.round(durationHours * 60) : undefined,
      closed,
      assignee,
      escalatedTo,
    });
  }

  // ---- Ordinary transactions to reach ~200 total
  const ordinaryCount = Math.max(0, 200 - txs.length);
  for (let i = 0; i < ordinaryCount; i++) {
    const customer = pick(rnd, allCustomers);
    const type = weighted<TransactionType>(rnd, [
      { v: 'WALLET_TOPUP', w: 25 },
      { v: 'WALLET_TRANSFER', w: 30 },
      { v: 'MERCHANT_PAYMENT', w: 30 },
      { v: 'SUBSCRIPTION_PAYMENT', w: 15 },
    ]);
    const merchant = type === 'MERCHANT_PAYMENT' ? pick(rnd, merchants.filter((m) => !SUBSCRIPTION_MERCHANTS.has(m.id))) : type === 'SUBSCRIPTION_PAYMENT' ? pick(rnd, merchants.filter((m) => SUBSCRIPTION_MERCHANTS.has(m.id))) : undefined;
    let status: TransactionStatus = weighted<TransactionStatus>(rnd, [
      { v: 'COMPLETED', w: 92 },
      { v: 'FAILED', w: 5 },
      { v: 'CANCELLED', w: 3 },
    ]);
    if (status === 'CANCELLED' && type !== 'WALLET_TRANSFER') status = 'COMPLETED';
    const amount = type === 'WALLET_TOPUP' ? pick(rnd, [50, 100, 150, 200, 250, 300, 500]) : amountFor(rnd, merchant);
    txs.push(
      makeTx({
        id: tempTxId(),
        customer,
        type,
        amount,
        status,
        createdAt: new Date(base - between(rnd, 0.1, 84) * DAY).toISOString(),
        merchant,
        counterparty: type === 'WALLET_TRANSFER' ? walletParty(otherCustomer(customer)) : undefined,
      }),
    );
  }

  // ---- Assign final ids chronologically
  const sortedTx = [...txs].sort((a, b) => a.createdAt.localeCompare(b.createdAt));
  const idMap = new Map<string, string>();
  sortedTx.forEach((t, i) => idMap.set(t.id, `TX-${String(601 + i).padStart(4, '0')}`));
  const finalTx = sortedTx.map((t) => {
    const nid = idMap.get(t.id)!;
    const { reference, providerReference } = refFor(nid);
    return {
      ...t,
      id: nid,
      reference,
      providerReference: t.providerReference ? providerReference : undefined,
      events: t.events.map((e, i) => ({ ...e, id: `${nid}-E${i + 1}` })),
    };
  });

  const sortedTemps = [...temps].sort((a, b) => a.createdAt.localeCompare(b.createdAt));
  const complaints: Complaint[] = sortedTemps.map((t, i) => {
    const id = `C-${String(601 + i).padStart(4, '0')}`;
    const txId = t.tempTx ? idMap.get(t.tempTx) : undefined;
    const tpl = TEMPLATES[t.plan.category][t.templateIndex];
    const fill = (s: string) =>
      s
        .replace('{amt}', t.amount.toFixed(2))
        .replace('{m}', t.merchant?.name ?? 'the merchant')
        .replace('{tx}', txId ?? 'the transaction');
    const description = fill(t.lang === 'ar' ? tpl.ar : tpl.en);
    const translation = fill(t.lang === 'ar' ? tpl.en : tpl.ar);
    const steps: Step[] = [S.created(t.customer.id)];
    const rv = t.assignee ?? 'EMP-06';
    let review: ComplaintSpec['review'] = 'PENDING';
    if (t.status !== 'NEW') {
      review = t.status === 'ASSIGNED' && rnd() < 0.5 ? 'PENDING' : 'ACCEPTED';
      if (review === 'ACCEPTED') steps.push(S.ai(8, rv, t.plan.category, PRIORITY_BY_CATEGORY[t.plan.category]));
      steps.push(S.assign(20, 'EMP-06', t.assignee!));
      if (t.status !== 'ASSIGNED') steps.push(S.status(45, t.assignee!, 'ASSIGNED', 'UNDER_INVESTIGATION'));
      if (t.escalatedTo) steps.push(S.escalate(70, t.assignee!, t.escalatedTo));
      if (t.status === 'AWAITING_INFORMATION') steps.push(S.info(120, t.assignee!, t.lang === 'ar' ? 'يرجى تزويدنا بمزيد من التفاصيل حول المشكلة.' : 'Please share more details about the issue.', 'UNDER_INVESTIGATION'));
      if (t.resolvedAfterMin) {
        steps.push(S.resolved(t.resolvedAfterMin, t.assignee!, 'Investigation completed and the customer was informed (synthetic record).', 'UNDER_INVESTIGATION'));
        if (t.closed) steps.push(S.closed(t.resolvedAfterMin + 3 * 1440, t.assignee!));
      }
    }
    const c = makeComplaint({
      id,
      customerId: t.customer.id,
      category: t.plan.category,
      description,
      lang: t.lang,
      translation,
      tx: txId,
      status: t.status === 'AWAITING_INFORMATION' ? 'AWAITING_INFORMATION' : t.status,
      createdAt: t.createdAt,
      assignee: t.assignee,
      escalatedTo: t.escalatedTo,
      review,
      reviewer: review === 'ACCEPTED' ? rv : undefined,
      finalCategory: review === 'ACCEPTED' ? t.plan.category : undefined,
      finalPriority: review === 'ACCEPTED' ? PRIORITY_BY_CATEGORY[t.plan.category] : undefined,
      steps,
    });
    return { ...c, updatedAt: addMs(c.updatedAt, 0) };
  });

  return { customers, transactions: finalTx, complaints };
}
