import type { AppNotification } from '@/types/domain';
import { ago } from '@/utils/time';
import { makeNotification, notif } from '@/services/notificationService';

export function createShowcaseNotifications(): AppNotification[] {
  const list: AppNotification[] = [
    makeNotification('CUSTOMER', 'CUS-1001', notif.complaintInfoRequested('C-1003'), '/customer/complaints/C-1003', ago({ days: 4, hours: 22 })),
    makeNotification('CUSTOMER', 'CUS-1001', notif.txDelayed('TX-1003'), '/customer/transactions/TX-1003', ago({ minutes: 30 })),
    makeNotification('CUSTOMER', 'CUS-1001', notif.refundProcessing('TX-1007'), '/customer/transactions/TX-1007', ago({ days: 3 }), true),
    makeNotification('CUSTOMER', 'CUS-1001', notif.securityTip(), '/customer/assistant', ago({ days: 6 }), true),
    makeNotification('OPERATIONS', 'EMP-01', notif.criticalComplaint('C-1006'), '/operations/complaints/C-1006', ago({ minutes: 38 })),
    makeNotification('OPERATIONS', 'EMP-01', notif.newComplaint('C-1010'), '/operations/complaints/C-1010', ago({ days: 1, hours: 2 })),
    makeNotification('OPERATIONS', 'EMP-01', notif.providerMismatch('TX-1018'), '/operations/transactions?tx=TX-1018', ago({ hours: 5 })),
  ];
  // deterministic ids make seeded notifications stable
  return list.map((n, i) => ({ ...n, id: `N-SEED-${i + 1}` }));
}
