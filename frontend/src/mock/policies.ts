import type { PolicyDocument } from '@/types/domain';

/** Fictional knowledge-base documents paraphrasing the business specification. All values are simulated. */
export const policyDocuments: PolicyDocument[] = [
  {
    id: 'POL-OVERVIEW',
    version: '1.0',
    title: { en: 'Company Overview & Services', ar: 'نظرة عامة على الشركة والخدمات' },
    sections: [
      {
        id: 'POL-OVERVIEW-1',
        number: '1',
        title: { en: 'Services', ar: 'الخدمات' },
        excerpt: {
          en: 'PayFlow Wallet offers digital wallet management, wallet top-ups, internal money transfers between PayFlow users, online merchant payments, subscription payments and refund requests.',
          ar: 'تقدّم PayFlow Wallet إدارة المحفظة الرقمية، وشحن المحفظة، والتحويلات الداخلية بين مستخدمي PayFlow، والدفع للتجار عبر الإنترنت، ومدفوعات الاشتراكات، وطلبات الاسترداد.',
        },
      },
      {
        id: 'POL-OVERVIEW-2',
        number: '2',
        title: { en: 'Out-of-scope services', ar: 'الخدمات غير المشمولة' },
        excerpt: {
          en: 'Bank withdrawals, international remittances, foreign exchange and real banking integrations are not supported in the current prototype.',
          ar: 'السحب المصرفي والحوالات الدولية وصرف العملات والربط المصرفي الحقيقي غير مدعومة في النموذج الحالي.',
        },
      },
    ],
  },
  {
    id: 'POL-FEES',
    version: '1.0',
    title: { en: 'Fees & Limits Policy', ar: 'سياسة الرسوم والحدود' },
    sections: [
      {
        id: 'POL-FEES-1',
        number: '1',
        title: { en: 'Wallet balance and transaction limits', ar: 'حدود الرصيد والمعاملات' },
        excerpt: {
          en: 'Maximum wallet balance: $2,000. Maximum single wallet transfer: $500. Maximum daily outgoing transfers: $1,000. Maximum single top-up: $500. Maximum daily top-ups: $1,500. Transactions exceeding these limits are rejected or flagged for review.',
          ar: 'الحد الأقصى لرصيد المحفظة: 2,000 دولار. الحد الأقصى للتحويل الواحد: 500 دولار. الحد الأقصى للتحويلات الصادرة يوميًا: 1,000 دولار. الحد الأقصى للشحن الواحد: 500 دولار. الحد الأقصى للشحن اليومي: 1,500 دولار. تُرفض المعاملات التي تتجاوز هذه الحدود أو تُحال للمراجعة.',
        },
      },
      {
        id: 'POL-FEES-2',
        number: '2',
        title: { en: 'Transaction fees', ar: 'رسوم المعاملات' },
        excerpt: {
          en: 'Internal wallet transfer: $0.50. Wallet top-up, online merchant payment and refund processing are free. The fee is shown before the customer confirms a transfer. Failed or cancelled transfers are not charged a fee. The wallet balance must cover the amount plus the applicable fee.',
          ar: 'التحويل الداخلي بين المحافظ: 0.50 دولار. شحن المحفظة والدفع للتجار ومعالجة الاسترداد مجانية. يُعرض الرسم قبل تأكيد التحويل. لا تُحتسب رسوم على التحويلات الفاشلة أو الملغاة. يجب أن يغطي رصيد المحفظة المبلغ والرسم المطبّق.',
        },
      },
      {
        id: 'POL-FEES-3',
        number: '3',
        title: { en: 'Subscription prices', ar: 'أسعار الاشتراكات' },
        excerpt: {
          en: 'Subscription prices are set by the external merchant, not by PayFlow Wallet.',
          ar: 'تحدد الجهة التاجرة الخارجية أسعار الاشتراكات، وليس PayFlow Wallet.',
        },
      },
    ],
  },
  {
    id: 'POL-TXN',
    version: '1.0',
    title: { en: 'Transaction Processing Policy', ar: 'سياسة معالجة المعاملات' },
    sections: [
      {
        id: 'POL-TXN-1',
        number: '1',
        title: { en: 'Transaction statuses', ar: 'حالات المعاملات' },
        excerpt: {
          en: 'Created, Pending, Processing, Completed, Failed, Cancelled and Reversed. Pending does not mean successful. Processing does not mean the recipient has received the money. Completed requires confirmation from the relevant records. Failed does not by itself prove the money was returned. Reversed must be supported by a recorded reversal event.',
          ar: 'تم الإنشاء، قيد الانتظار، قيد المعالجة، مكتملة، فشلت، ملغاة، وتم عكسها. "قيد الانتظار" لا تعني النجاح. "قيد المعالجة" لا تعني أن المستلم حصل على المبلغ. تتطلب "مكتملة" تأكيدًا من السجلات ذات الصلة. "فشلت" لا تثبت وحدها إعادة المبلغ. يجب أن يدعم "تم عكسها" حدثُ عكس مسجّل.',
        },
      },
      {
        id: 'POL-TXN-2',
        number: '2',
        title: { en: 'Expected processing times', ar: 'أوقات المعالجة المتوقعة' },
        excerpt: {
          en: 'Wallet transfer: usually within seconds (investigate after 30 minutes). Top-up: usually within 5 minutes (after 30 minutes). Merchant payment: usually within 2 minutes (after 15 minutes). Subscription payment: depends on merchant confirmation (after 30 minutes). Refund: 5–10 business days after approval (beyond 10 business days). These are service targets, not guaranteed times.',
          ar: 'التحويل بين المحافظ: عادةً خلال ثوانٍ (يُحقَّق بعد 30 دقيقة). الشحن: عادةً خلال 5 دقائق (بعد 30 دقيقة). الدفع للتاجر: عادةً خلال دقيقتين (بعد 15 دقيقة). دفع الاشتراك: يعتمد على تأكيد التاجر (بعد 30 دقيقة). الاسترداد: من 5 إلى 10 أيام عمل بعد الموافقة (عند تجاوز 10 أيام عمل). هذه أهداف خدمة وليست أوقاتًا مضمونة.',
        },
      },
      {
        id: 'POL-TXN-3',
        number: '3',
        title: { en: 'Source of truth', ar: 'مصدر الحقيقة' },
        excerpt: {
          en: 'Transaction facts come from the transaction database. Provider confirmation records are compared with internal records; conflicting or incomplete records are flagged for investigation.',
          ar: 'تأتي وقائع المعاملات من قاعدة بيانات المعاملات. تُقارن سجلات تأكيد مزوّد الدفع بالسجلات الداخلية، وتُحال السجلات المتعارضة أو غير المكتملة للتحقيق.',
        },
      },
    ],
  },
  {
    id: 'POL-REFUND',
    version: '1.0',
    title: { en: 'Refund & Cancellation Policy', ar: 'سياسة الاسترداد والإلغاء' },
    sections: [
      {
        id: 'POL-REFUND-1',
        number: '1',
        title: { en: 'Refund requests', ar: 'طلبات الاسترداد' },
        excerpt: {
          en: 'Customers may request refunds for eligible transactions. Each request is evaluated using the original transaction, its status, merchant information, eligibility rules and supporting events. Submitting a request does not mean it is approved. Statuses: Requested, Under Review, Approved, Processing, Completed, Rejected.',
          ar: 'يمكن للعملاء طلب استرداد للمعاملات المؤهلة. يُقيَّم كل طلب بناءً على المعاملة الأصلية وحالتها ومعلومات التاجر وقواعد الأهلية والأحداث الداعمة. تقديم الطلب لا يعني الموافقة عليه. الحالات: مطلوب، قيد المراجعة، موافق عليه، قيد المعالجة، مكتمل، مرفوض.',
        },
      },
      {
        id: 'POL-REFUND-2',
        number: '2',
        title: { en: 'Cancellation rules', ar: 'قواعد الإلغاء' },
        excerpt: {
          en: 'A wallet transfer can be cancelled only if it has not entered an irreversible processing stage. Completed transfers cannot be cancelled automatically by the AI agent. Completed merchant payments follow the merchant refund process. Any uncertain or disputed cancellation is escalated to a human support employee.',
          ar: 'لا يمكن إلغاء التحويل إلا إذا لم يدخل مرحلة معالجة لا رجعة فيها. لا يستطيع الوكيل الذكي إلغاء التحويلات المكتملة تلقائيًا. تتبع المدفوعات المكتملة للتجار عملية الاسترداد لدى التاجر. يُحال أي إلغاء غير مؤكد أو متنازع عليه إلى موظف دعم بشري.',
        },
      },
      {
        id: 'POL-REFUND-3',
        number: '3',
        title: { en: 'Subscription cancellation', ar: 'إلغاء الاشتراك' },
        excerpt: {
          en: 'Cancelling a subscription does not automatically refund completed payments. Cancellation stops future renewals only when confirmed by the subscription system. A charge after a recorded cancellation must be investigated.',
          ar: 'إلغاء الاشتراك لا يُعيد تلقائيًا المدفوعات المكتملة. يوقف الإلغاء التجديدات المستقبلية فقط عند تأكيده من نظام الاشتراكات. يجب التحقيق في أي خصم بعد إلغاء مسجّل.',
        },
      },
      {
        id: 'POL-REFUND-4',
        number: '4',
        title: { en: 'AI limits', ar: 'حدود الوكيل الذكي' },
        excerpt: {
          en: 'The AI agent cannot approve refunds or execute financial reversals independently.',
          ar: 'لا يستطيع الوكيل الذكي الموافقة على الاسترداد أو تنفيذ عمليات عكس مالية بشكل مستقل.',
        },
      },
    ],
  },
  {
    id: 'POL-COMPLAINT',
    version: '1.0',
    title: { en: 'Dispute & Complaint Handling Policy', ar: 'سياسة معالجة النزاعات والشكاوى' },
    sections: [
      {
        id: 'POL-COMPLAINT-1',
        number: '1',
        title: { en: 'Complaint categories', ar: 'فئات الشكاوى' },
        excerpt: {
          en: 'Delayed Transfer, Duplicate Charge, Unauthorized Transaction, Failed Payment, Missing Refund, Incorrect Recipient, Unexpected Subscription Charge, Account Access Problem, Unexpected Transaction Fee, and Other.',
          ar: 'تحويل متأخر، خصم مكرر، معاملة غير مصرح بها، دفعة فاشلة، استرداد مفقود، مستلم خاطئ، خصم اشتراك غير متوقع، مشكلة في الوصول للحساب، رسوم معاملة غير متوقعة، وأخرى.',
        },
      },
      {
        id: 'POL-COMPLAINT-2',
        number: '2',
        title: { en: 'Priority levels', ar: 'مستويات الأولوية' },
        excerpt: {
          en: 'Priority 1 (Critical): unauthorized transactions, suspected account takeover, lost access with suspicious activity. Priority 2 (High): duplicate deductions, transfers not received after the expected period, missing refunds beyond the expected period, incorrect recipient. Priority 3 (Normal): general fee, subscription, processing-time or service questions.',
          ar: 'الأولوية 1 (حرجة): المعاملات غير المصرح بها، الاشتباه في اختراق الحساب، فقدان الوصول مع نشاط مشبوه. الأولوية 2 (عالية): الخصم المكرر، التحويلات غير المستلمة بعد المدة المتوقعة، الاستردادات المتأخرة، المستلم الخاطئ. الأولوية 3 (عادية): استفسارات الرسوم والاشتراكات وأوقات المعالجة والخدمة العامة.',
        },
      },
      {
        id: 'POL-COMPLAINT-3',
        number: '3',
        title: { en: 'Complaint statuses', ar: 'حالات الشكاوى' },
        excerpt: {
          en: 'New, Awaiting Information, Assigned, Under Investigation, Resolved and Closed.',
          ar: 'جديدة، بانتظار معلومات، مُسندة، قيد التحقيق، تم الحل، ومغلقة.',
        },
      },
      {
        id: 'POL-COMPLAINT-4',
        number: '4',
        title: { en: 'Human escalation', ar: 'التصعيد البشري' },
        excerpt: {
          en: 'A complaint is escalated when transaction information is inconsistent, unauthorized activity is suspected, a financial dispute needs investigation, no policy covers the situation, evidence is unavailable, the next step is unreliable, or an action requires human authorization. A structured summary is prepared before escalation.',
          ar: 'يُصعَّد الاستفسار عند تعارض معلومات المعاملة، أو الاشتباه بنشاط غير مصرح به، أو الحاجة للتحقيق في نزاع مالي، أو عدم وجود سياسة تغطي الحالة، أو غياب الأدلة، أو تعذّر تحديد خطوة موثوقة، أو عندما يتطلب الإجراء تفويضًا بشريًا. يُعدّ ملخص منظّم قبل التصعيد.',
        },
      },
    ],
  },
  {
    id: 'POL-KYC',
    version: '1.0',
    title: { en: 'Account & KYC Policy', ar: 'سياسة الحساب والتحقق من الهوية' },
    sections: [
      {
        id: 'POL-KYC-1',
        number: '1',
        title: { en: 'Verified accounts', ar: 'الحسابات الموثّقة' },
        excerpt: {
          en: 'For the prototype, all test accounts are assumed to be identity-verified. Account access must be verified before sensitive transaction information is retrieved.',
          ar: 'في هذا النموذج، تُعتبر جميع الحسابات التجريبية موثّقة الهوية. يجب التحقق من الوصول إلى الحساب قبل استرجاع معلومات المعاملات الحساسة.',
        },
      },
    ],
  },
  {
    id: 'POL-SECURITY',
    version: '1.0',
    title: { en: 'Security & Fraud Policy', ar: 'سياسة الأمان والاحتيال' },
    sections: [
      {
        id: 'POL-SECURITY-1',
        number: '1',
        title: { en: 'Data protection rules', ar: 'قواعد حماية البيانات' },
        excerpt: {
          en: 'Customers can access only their own transaction information. A transaction ID alone is never proof of ownership. Passwords, PINs, OTP codes, CVV values and full card numbers must never be requested through chat. Personal and financial data is not exposed to unauthorized users.',
          ar: 'يمكن للعملاء الوصول إلى معلومات معاملاتهم فقط. معرّف المعاملة وحده ليس دليلًا على الملكية. لا يجوز طلب كلمات المرور أو الأرقام السرية أو رموز التحقق أو CVV أو أرقام البطاقات الكاملة عبر المحادثة. لا تُكشف البيانات الشخصية والمالية لغير المصرّح لهم.',
        },
      },
      {
        id: 'POL-SECURITY-2',
        number: '2',
        title: { en: 'Unauthorized activity', ar: 'النشاط غير المصرح به' },
        excerpt: {
          en: 'Reports of unauthorized transactions are Priority 1. The case is flagged immediately and directed to the security team. Unsupported accusations of fraud are avoided, and sensitive account details are not exposed.',
          ar: 'تُصنَّف بلاغات المعاملات غير المصرح بها بأولوية 1. تُوسم الحالة فورًا وتُوجَّه إلى فريق الأمان. تُتجنب الاتهامات غير المدعومة بالاحتيال ولا تُكشف تفاصيل الحساب الحساسة.',
        },
      },
      {
        id: 'POL-SECURITY-3',
        number: '3',
        title: { en: 'AI action limits', ar: 'حدود إجراءات الوكيل الذكي' },
        excerpt: {
          en: 'The AI agent does not transfer money, approve refunds or perform irreversible financial actions without authorized controls.',
          ar: 'لا يحوّل الوكيل الذكي الأموال ولا يوافق على الاسترداد ولا ينفّذ إجراءات مالية لا رجعة فيها دون ضوابط مصرّح بها.',
        },
      },
    ],
  },
  {
    id: 'POL-SUPPORT',
    version: '1.0',
    title: { en: 'Customer Support & Escalation Policy', ar: 'سياسة دعم العملاء والتصعيد' },
    sections: [
      {
        id: 'POL-SUPPORT-1',
        number: '1',
        title: { en: 'Support agent permissions', ar: 'صلاحيات موظف الدعم' },
        excerpt: {
          en: 'Authorized support employees review complaints and transactions, investigate problems, update complaint status, approve or reject actions within their permissions, and escalate complex cases to specialized departments.',
          ar: 'يراجع موظفو الدعم المصرّح لهم الشكاوى والمعاملات، ويحققون في المشكلات، ويحدّثون حالة الشكوى، ويوافقون أو يرفضون الإجراءات ضمن صلاحياتهم، ويصعّدون الحالات المعقدة إلى الأقسام المتخصصة.',
        },
      },
      {
        id: 'POL-SUPPORT-2',
        number: '2',
        title: { en: 'Escalation summary', ar: 'ملخص التصعيد' },
        excerpt: {
          en: 'An escalation summary includes: complaint ID, customer ID, category, related transaction ID, reported issue, verified transaction facts, policy references, recommended next step and the escalation reason.',
          ar: 'يتضمن ملخص التصعيد: رقم الشكوى، رقم العميل، الفئة، رقم المعاملة المرتبطة، المشكلة المبلّغ عنها، الوقائع المؤكدة للمعاملة، المراجع السياسية، الخطوة الموصى بها، وسبب التصعيد.',
        },
      },
    ],
  },
];
