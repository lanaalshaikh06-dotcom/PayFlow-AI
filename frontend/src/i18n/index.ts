import i18n from 'i18next';
import { initReactI18next } from 'react-i18next';
import { ar } from './ar';
import { en } from './en';
import type { ApiLanguage } from '@/types/api';

const STORAGE_KEY = 'payflow_ui_language';

function readInitialLanguage(): ApiLanguage {
  try {
    const saved = window.localStorage.getItem(STORAGE_KEY);
    if (saved === 'ar' || saved === 'en') {
      return saved;
    }
  } catch {
    // Ignore storage access errors
  }
  return 'en';
}

export function applyDocumentDirection(lang: ApiLanguage): void {
  if (typeof document === 'undefined') return;
  document.documentElement.lang = lang;
  document.documentElement.dir = lang === 'ar' ? 'rtl' : 'ltr';
}

const initialLanguage = typeof window !== 'undefined' ? readInitialLanguage() : 'en';

void i18n.use(initReactI18next).init({
  resources: {
    en: { translation: en },
    ar: { translation: ar },
  },
  lng: initialLanguage,
  fallbackLng: 'en',
  interpolation: { escapeValue: false },
});

applyDocumentDirection(initialLanguage);

i18n.on('languageChanged', (lng) => {
  const normalized: ApiLanguage = lng === 'ar' ? 'ar' : 'en';
  applyDocumentDirection(normalized);
  try {
    window.localStorage.setItem(STORAGE_KEY, normalized);
  } catch {
    // Ignore storage access errors
  }
});

export function toggleUiLanguage(): ApiLanguage {
  const next: ApiLanguage = i18n.language === 'ar' ? 'en' : 'ar';
  void i18n.changeLanguage(next);
  return next;
}

export default i18n;
