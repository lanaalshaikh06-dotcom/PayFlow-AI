import type { AppNotification, LocalizedMessage } from '@/types/domain';
import { uid } from '@/utils/ids';

export const notif = {
  complaintReceived: (id: string): LocalizedMessage => ({ key: 'notif.complaintReceived', params: { id } }),
  complaintInfoRequested: (id: string): LocalizedMessage => ({ key: 'notif.complaintInfoRequested', params: { id } }),
  complaintResolved: (id: string): LocalizedMessage => ({ key: 'notif.complaintResolved', params: { id } }),
  complaintAssigned: (id: string): LocalizedMessage => ({ key: 'notif.complaintAssigned', params: { id } }),
  txDelayed: (id: string): LocalizedMessage => ({ key: 'notif.txDelayed', params: { id } }),
  refundProcessing: (id: string): LocalizedMessage => ({ key: 'notif.refundProcessing', params: { id } }),
  securityTip: (): LocalizedMessage => ({ key: 'notif.securityTip' }),
  newComplaint: (id: string): LocalizedMessage => ({ key: 'notif.newComplaint', params: { id } }),
  criticalComplaint: (id: string): LocalizedMessage => ({ key: 'notif.criticalComplaint', params: { id } }),
  customerReplied: (id: string): LocalizedMessage => ({ key: 'notif.customerReplied', params: { id } }),
  providerMismatch: (id: string): LocalizedMessage => ({ key: 'notif.providerMismatch', params: { id } }),
};

export function makeNotification(
  audience: AppNotification['audience'],
  recipientId: string,
  message: LocalizedMessage,
  link: string,
  at: string = new Date().toISOString(),
  read = false,
): AppNotification {
  return { id: uid('N'), audience, recipientId, at, read, message, link };
}
