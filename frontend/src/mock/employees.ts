import type { Employee } from '@/types/domain';

export const employees: Employee[] = [
  { id: 'EMP-01', name: { en: 'Sara Mansour', ar: 'سارة منصور' }, role: 'SENIOR_SUPPORT_AGENT', team: 'CUSTOMER_SUPPORT', email: 'sara.mansour@payflow.example' },
  { id: 'EMP-02', name: { en: 'Ahmed Nasser', ar: 'أحمد ناصر' }, role: 'SUPPORT_AGENT', team: 'CUSTOMER_SUPPORT', email: 'ahmed.nasser@payflow.example' },
  { id: 'EMP-03', name: { en: 'Lina Odeh', ar: 'لينا عودة' }, role: 'PAYMENT_OPS_ANALYST', team: 'PAYMENT_OPERATIONS', email: 'lina.odeh@payflow.example' },
  { id: 'EMP-04', name: { en: 'James Carter', ar: 'جيمس كارتر' }, role: 'PAYMENT_OPS_LEAD', team: 'PAYMENT_OPERATIONS', email: 'james.carter@payflow.example' },
  { id: 'EMP-05', name: { en: 'Rania Youssef', ar: 'رانيا يوسف' }, role: 'SECURITY_ANALYST', team: 'SECURITY', email: 'rania.youssef@payflow.example' },
  { id: 'EMP-06', name: { en: 'Tariq Hamdan', ar: 'طارق حمدان' }, role: 'SUPPORT_SUPERVISOR', team: 'CUSTOMER_SUPPORT', email: 'tariq.hamdan@payflow.example' },
];
