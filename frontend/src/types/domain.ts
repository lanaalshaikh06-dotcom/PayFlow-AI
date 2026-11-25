export type Lang = 'en' | 'ar';
export type Bilingual = { en: string; ar: string };

export type TransactionType =
  | 'WALLET_TRANSFER'
  | 'WALLET_TOPUP'
  | 'MERCHANT_PAYMENT'
  | 'SUBSCRIPTION_PAYMENT'
  | 'REFUND';
export type TransactionStatus =
  | 'CREATED'
  | 'PENDING'
  | 'PROCESSING'
  | 'COMPLETED'
  | 'FAILED'
  | 'CANCELLED'
  | 'REVERSED';
export type RefundStatus =
  | 'REQUESTED'
  | 'UNDER_REVIEW'
  | 'APPROVED'
  | 'PROCESSING'
  | 'COMPLETED'
  | 'REJECTED';
export type ComplaintCategory =
  | 'DELAYED_TRANSFER'
  | 'DUPLICATE_CHARGE'
  | 'UNAUTHORIZED_TRANSACTION'
  | 'FAILED_PAYMENT'
  | 'MISSING_REFUND'
  | 'INCORRECT_RECIPIENT'
  | 'UNEXPECTED_SUBSCRIPTION_CHARGE'
  | 'ACCOUNT_ACCESS'
  | 'UNEXPECTED_FEE'
  | 'OTHER';
export type Priority = 'P1_CRITICAL' | 'P2_HIGH' | 'P3_NORMAL';
export type ComplaintStatus =
  | 'NEW'
  | 'AWAITING_INFORMATION'
  | 'ASSIGNED'
  | 'UNDER_INVESTIGATION'
  | 'RESOLVED'
  | 'CLOSED';
export type EscalationTeam = 'PAYMENT_OPERATIONS' | 'SECURITY' | 'DISPUTES';
export type TxEventCode =
  | 'CREATED'
  | 'FEE_DISPLAYED'
  | 'DEBITED'
  | 'PENDING'
  | 'PROCESSING'
  | 'SENT_TO_PROVIDER'
  | 'PROVIDER_CONFIRMED'
  | 'PROVIDER_FAILED'
  | 'CREDITED'
  | 'COMPLETED'
  | 'FAILED'
  | 'CANCELLED'
  | 'REVERSAL_INITIATED'
  | 'REVERSED'
  | 'REFUND_REQUESTED'
  | 'REFUND_APPROVED'
  | 'REFUND_PROCESSING'
  | 'REFUND_COMPLETED'
  | 'SUBSCRIPTION_CANCELLED'
  | 'LIMIT_CHECK_FAILED';
export type TxWarning =
  | 'EXCEEDS_SLA'
  | 'PROVIDER_MISMATCH'
  | 'DUPLICATE_SUSPECTED'
  | 'LIMIT_EXCEEDED'
  | 'MISSING_REVERSAL'
  | 'UNUSUAL_ACTIVITY';

/** Services return keys + params, never pre-built strings, so the UI language stays independent of data. */
export interface LocalizedMessage {
  key: string;
  params?: Record<string, string | number>;
}

export interface Party {
  name: Bilingual;
  identifier: string;
}

export interface TxEvent {
  id: string;
  at: string;
  code: TxEventCode;
  source: 'INTERNAL' | 'PROVIDER' | 'SYSTEM';
}

export interface Transaction {
  id: string;
  customerId: string;
  type: TransactionType;
  direction: 'IN' | 'OUT';
  amount: number;
  fee: number;
  currency: 'USD';
  status: TransactionStatus;
  createdAt: string;
  updatedAt: string;
  sender?: Party;
  recipient?: Party;
  merchantId?: string;
  reference: string;
  providerReference?: string;
  providerStatus?: 'CONFIRMED' | 'FAILED' | 'UNCONFIRMED';
  refundStatus?: RefundStatus;
  relatedTransactionId?: string;
  events: TxEvent[];
}

export interface Merchant {
  id: string;
  name: string;
  category: Bilingual;
}

export interface Customer {
  id: string;
  name: Bilingual;
  email: string;
  phone: string;
  walletId: string;
  balance: number;
  kycVerified: true;
  joinedAt: string;
  city: Bilingual;
  preferredLanguage: Lang;
}

export type EmployeeRole =
  | 'SUPPORT_AGENT'
  | 'SENIOR_SUPPORT_AGENT'
  | 'PAYMENT_OPS_ANALYST'
  | 'PAYMENT_OPS_LEAD'
  | 'SECURITY_ANALYST'
  | 'SUPPORT_SUPERVISOR';

export interface Employee {
  id: string;
  name: Bilingual;
  role: EmployeeRole;
  team: 'CUSTOMER_SUPPORT' | EscalationTeam;
  email: string;
}

export type ActivityType =
  | 'CREATED'
  | 'STATUS_CHANGED'
  | 'ASSIGNED'
  | 'NOTE'
  | 'INFO_REQUESTED'
  | 'CUSTOMER_REPLY'
  | 'ESCALATED'
  | 'RESOLVED'
  | 'AI_REVIEWED';

export interface ComplaintActivity {
  id: string;
  at: string;
  type: ActivityType;
  actor: { kind: 'CUSTOMER' | 'EMPLOYEE' | 'SYSTEM'; id?: string };
  visibility: 'INTERNAL' | 'CUSTOMER';
  /** raw user-entered text only */
  message?: string;
  fromStatus?: ComplaintStatus;
  toStatus?: ComplaintStatus;
  assigneeId?: string;
  team?: EscalationTeam;
  category?: ComplaintCategory;
  priority?: Priority;
}

export interface AiReview {
  status: 'PENDING' | 'ACCEPTED' | 'OVERRIDDEN';
  reviewedBy?: string;
  reviewedAt?: string;
  finalCategory?: ComplaintCategory;
  finalPriority?: Priority;
}

export interface Complaint {
  id: string;
  customerId: string;
  category: ComplaintCategory;
  description: string;
  originalLanguage: Lang;
  /** seed only; shown as a "simulated translation" */
  descriptionTranslation?: string;
  relatedTransactionId?: string;
  status: ComplaintStatus;
  priority: Priority;
  assigneeId?: string;
  escalatedTo?: EscalationTeam;
  channel: 'PORTAL' | 'ASSISTANT';
  createdAt: string;
  updatedAt: string;
  resolvedAt?: string;
  resolution?: string;
  aiReview: AiReview;
  activity: ComplaintActivity[];
}

export interface AppNotification {
  id: string;
  audience: 'CUSTOMER' | 'OPERATIONS';
  recipientId: string;
  at: string;
  read: boolean;
  message: LocalizedMessage;
  link: string;
}

export interface ChatAction {
  labelKey: string;
  to: string;
}

export interface ChatMessage {
  id: string;
  role: 'user' | 'assistant';
  at: string;
  lang: Lang;
  text?: string;
  blocks?: LocalizedMessage[];
  citations?: string[];
  actions?: ChatAction[];
  transactionId?: string;
  complaintId?: string;
  error?: boolean;
  /** original user text for retry on error bubbles */
  retryText?: string;
}

export interface Conversation {
  id: string;
  customerId: string;
  createdAt: string;
  updatedAt: string;
  title: string;
  messages: ChatMessage[];
}

export interface NotificationPreferences {
  email: boolean;
  sms: boolean;
  push: boolean;
  transactionUpdates: boolean;
  complaintUpdates: boolean;
  securityAlerts: true;
}

export interface DemoState {
  version: 1;
  customers: Customer[];
  employees: Employee[];
  transactions: Transaction[];
  complaints: Complaint[];
  notifications: AppNotification[];
  conversations: Conversation[];
  preferences: { notifications: NotificationPreferences };
  simulateAssistantError: boolean;
}

export interface PolicySection {
  id: string;
  number: string;
  title: Bilingual;
  excerpt: Bilingual;
}
export interface PolicyDocument {
  id: string;
  title: Bilingual;
  version: string;
  sections: PolicySection[];
}

export type Role = 'customer' | 'operations';
export interface Session {
  role: Role;
  userId: string;
}
