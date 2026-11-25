import type { Lang } from '@/types/domain';

const ARABIC = /[\u0600-\u06FF\u0750-\u077F]/;

export function detectLanguage(text: string): Lang {
  const arabic = (text.match(/[\u0600-\u06FF\u0750-\u077F]/g) ?? []).length;
  const latin = (text.match(/[A-Za-z]/g) ?? []).length;
  if (arabic === 0) return 'en';
  return arabic >= latin ? 'ar' : ARABIC.test(text) && latin === 0 ? 'ar' : 'en';
}

/** Normalizes Arabic-Indic digits and diacritics for keyword matching. */
export function normalize(text: string): string {
  return text
    .toLowerCase()
    .replace(/[\u064B-\u065F\u0670]/g, '')
    .replace(/[\u0660-\u0669]/g, (d) => String(d.charCodeAt(0) - 0x0660))
    .replace(/[أإآ]/g, 'ا')
    .replace(/ى/g, 'ي')
    .replace(/ة/g, 'ه');
}

/** Replaces 13–19 digit runs (possible card numbers) with a masked form. */
export function maskSensitive(text: string): string {
  return text.replace(/\b(?:\d[ -]?){13,19}\b/g, (m) => {
    const digits = m.replace(/\D/g, '');
    return `•••• ${digits.slice(-4)}`;
  });
}

export function containsSensitiveData(text: string): boolean {
  const t = normalize(text);
  if (/(?:\d[ -]?){13,19}/.test(t)) return true;
  return /\b(otp|pin|cvv|cvc|password|passcode)\b/.test(t) || /(رمز التحقق|كلمه المرور|الرقم السري|رمز الامان)/.test(t);
}

export function maskEmail(email: string): string {
  const [u, d] = email.split('@');
  if (!d) return email;
  return `${u.slice(0, 2)}•••@${d}`;
}

export function maskPhone(phone: string): string {
  return phone.length > 4 ? `${'•'.repeat(phone.length - 4)}${phone.slice(-4)}` : phone;
}

export function initials(name: string): string {
  return name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((p) => p[0])
    .join('')
    .toUpperCase();
}
