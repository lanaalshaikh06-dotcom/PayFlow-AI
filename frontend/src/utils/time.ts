export const MIN = 60_000;
export const HOUR = 60 * MIN;
export const DAY = 24 * HOUR;

export function now(): number {
  return Date.now();
}

export function ago(o: { days?: number; hours?: number; minutes?: number }, base: number = now()): string {
  const ms = (o.days ?? 0) * DAY + (o.hours ?? 0) * HOUR + (o.minutes ?? 0) * MIN;
  return new Date(base - ms).toISOString();
}

export function addMs(iso: string, ms: number): string {
  return new Date(new Date(iso).getTime() + ms).toISOString();
}

export function elapsedMinutes(iso: string, ref: number = now()): number {
  return Math.max(0, Math.floor((ref - new Date(iso).getTime()) / MIN));
}

/** Business days between two instants, skipping Saturday and Sunday. */
export function businessDaysBetween(a: string | number, b: string | number): number {
  const start = new Date(a);
  const end = new Date(b);
  if (end <= start) return 0;
  let count = 0;
  const cur = new Date(start);
  cur.setHours(0, 0, 0, 0);
  const last = new Date(end);
  last.setHours(0, 0, 0, 0);
  while (cur < last) {
    cur.setDate(cur.getDate() + 1);
    const d = cur.getDay();
    if (d !== 0 && d !== 6) count++;
  }
  return count;
}

export function startOfWeek(ts: number): number {
  const d = new Date(ts);
  d.setHours(0, 0, 0, 0);
  const diff = (d.getDay() + 6) % 7; // Monday start
  d.setDate(d.getDate() - diff);
  return d.getTime();
}

export function isSameDay(a: string | number, b: string | number): boolean {
  const x = new Date(a);
  const y = new Date(b);
  return x.getFullYear() === y.getFullYear() && x.getMonth() === y.getMonth() && x.getDate() === y.getDate();
}
