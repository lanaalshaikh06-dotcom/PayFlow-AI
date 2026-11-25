import type {
  Complaint,
  ComplaintCategory,
  ComplaintStatus,
  DemoState,
  Lang,
  Priority,
} from '@/types/domain';
import { nextId } from '@/utils/ids';
import { PRIORITY_BY_CATEGORY } from '@/mock/complaints';

export const COMPLAINT_CATEGORIES: ComplaintCategory[] = [
  'DELAYED_TRANSFER',
  'DUPLICATE_CHARGE',
  'UNAUTHORIZED_TRANSACTION',
  'FAILED_PAYMENT',
  'MISSING_REFUND',
  'INCORRECT_RECIPIENT',
  'UNEXPECTED_SUBSCRIPTION_CHARGE',
  'ACCOUNT_ACCESS',
  'UNEXPECTED_FEE',
  'OTHER',
];

export const COMPLAINT_STATUSES: ComplaintStatus[] = [
  'NEW',
  'AWAITING_INFORMATION',
  'ASSIGNED',
  'UNDER_INVESTIGATION',
  'RESOLVED',
  'CLOSED',
];

export const PRIORITIES: Priority[] = ['P1_CRITICAL', 'P2_HIGH', 'P3_NORMAL'];

export const priorityForCategory = (c: ComplaintCategory): Priority => PRIORITY_BY_CATEGORY[c];

const TRANSITIONS: Record<ComplaintStatus, ComplaintStatus[]> = {
  NEW: ['ASSIGNED', 'AWAITING_INFORMATION', 'UNDER_INVESTIGATION'],
  ASSIGNED: ['UNDER_INVESTIGATION', 'AWAITING_INFORMATION', 'RESOLVED'],
  UNDER_INVESTIGATION: ['AWAITING_INFORMATION', 'RESOLVED'],
  AWAITING_INFORMATION: ['UNDER_INVESTIGATION', 'ASSIGNED'],
  RESOLVED: ['CLOSED', 'UNDER_INVESTIGATION'],
  CLOSED: [],
};

export const allowedTransitions = (s: ComplaintStatus): ComplaintStatus[] => TRANSITIONS[s];

export const isOpen = (s: ComplaintStatus): boolean => s !== 'RESOLVED' && s !== 'CLOSED';

export const priorityRank: Record<Priority, number> = { P1_CRITICAL: 1, P2_HIGH: 2, P3_NORMAL: 3 };

export interface NewComplaintInput {
  customerId: string;
  category: ComplaintCategory;
  description: string;
  relatedTransactionId?: string;
  lang: Lang;
  channel?: Complaint['channel'];
}

export function buildNewComplaint(input: NewComplaintInput, state: Pick<DemoState, 'complaints'>, at: string = new Date().toISOString()): Complaint {
  const id = nextId('C', state.complaints.map((c) => c.id), 1001);
  return {
    id,
    customerId: input.customerId,
    category: input.category,
    description: input.description.trim(),
    originalLanguage: input.lang,
    relatedTransactionId: input.relatedTransactionId || undefined,
    status: 'NEW',
    priority: priorityForCategory(input.category),
    channel: input.channel ?? 'PORTAL',
    createdAt: at,
    updatedAt: at,
    aiReview: { status: 'PENDING' },
    activity: [
      {
        id: `${id}-A1`,
        at,
        type: 'CREATED',
        actor: { kind: 'CUSTOMER', id: input.customerId },
        visibility: 'CUSTOMER',
      },
    ],
  };
}

export type ComplaintView = 'all' | 'new' | 'open' | 'critical' | 'awaitingReview' | 'mine';

export interface ComplaintFilters {
  view?: ComplaintView;
  query?: string;
  status?: ComplaintStatus | '';
  category?: ComplaintCategory | '';
  priority?: Priority | '';
  assignee?: string | '' | 'UNASSIGNED';
  me?: string;
  customerNames?: Map<string, string>;
  sort?: 'date' | 'priority';
}

export function matchesView(c: Complaint, view: ComplaintView, me?: string): boolean {
  switch (view) {
    case 'all':
      return true;
    case 'new':
      return c.status === 'NEW';
    case 'open':
      return isOpen(c.status);
    case 'critical':
      return isOpen(c.status) && c.priority === 'P1_CRITICAL';
    case 'awaitingReview':
      return isOpen(c.status) && c.aiReview.status === 'PENDING';
    case 'mine':
      return !!me && c.assigneeId === me && isOpen(c.status);
  }
}

export function filterComplaints(list: Complaint[], f: ComplaintFilters): Complaint[] {
  const q = (f.query ?? '').trim().toLowerCase();
  const out = list.filter((c) => {
    if (!matchesView(c, f.view ?? 'all', f.me)) return false;
    if (q) {
      const hay = `${c.id} ${c.customerId} ${f.customerNames?.get(c.customerId) ?? ''} ${c.relatedTransactionId ?? ''}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    if (f.status && c.status !== f.status) return false;
    if (f.category && c.category !== f.category) return false;
    if (f.priority && c.priority !== f.priority) return false;
    if (f.assignee === 'UNASSIGNED' && c.assigneeId) return false;
    if (f.assignee && f.assignee !== 'UNASSIGNED' && c.assigneeId !== f.assignee) return false;
    return true;
  });
  return out.sort((a, b) => {
    if (f.sort === 'priority') {
      const d = priorityRank[a.priority] - priorityRank[b.priority];
      if (d !== 0) return d;
    }
    return b.createdAt.localeCompare(a.createdAt);
  });
}

export function complaintsForCustomer(list: Complaint[], customerId: string): Complaint[] {
  return list.filter((c) => c.customerId === customerId).sort((a, b) => b.createdAt.localeCompare(a.createdAt));
}

export function countByView(list: Complaint[], me?: string): Record<ComplaintView, number> {
  const views: ComplaintView[] = ['all', 'new', 'open', 'critical', 'awaitingReview', 'mine'];
  return Object.fromEntries(views.map((v) => [v, list.filter((c) => matchesView(c, v, me)).length])) as Record<ComplaintView, number>;
}
