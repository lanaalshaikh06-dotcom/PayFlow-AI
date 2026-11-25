import type { Merchant } from '@/types/domain';

export const merchants: Merchant[] = [
  { id: 'M-01', name: 'StreamBox', category: { en: 'Streaming', ar: 'البث والمحتوى' } },
  { id: 'M-02', name: 'LearnHub Academy', category: { en: 'Online learning', ar: 'التعلّم عبر الإنترنت' } },
  { id: 'M-03', name: 'CloudDesk Pro', category: { en: 'Software', ar: 'البرمجيات' } },
  { id: 'M-04', name: 'ShopNest', category: { en: 'Online store', ar: 'متجر إلكتروني' } },
  { id: 'M-05', name: 'QuickBite', category: { en: 'Food delivery', ar: 'توصيل الطعام' } },
  { id: 'M-06', name: 'MetroRide', category: { en: 'Transport', ar: 'النقل' } },
  { id: 'M-07', name: 'PixelPlay Games', category: { en: 'Digital games', ar: 'الألعاب الرقمية' } },
];

export const merchantById = (id?: string): Merchant | undefined => merchants.find((m) => m.id === id);
