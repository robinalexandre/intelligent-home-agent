/**
 * Dates, times and ages in French, as the native app writes them (HubDesign `RelativeAge`,
 * HubCore `Formatters`), in the browser's time zone.
 */

import { commonCopy } from './copy';

const LOCALE = 'fr-FR';
const MINUTE = 60_000;
const HOUR = 3_600_000;

function sameDay(a: Date, b: Date): boolean {
  return a.getFullYear() === b.getFullYear() && a.getMonth() === b.getMonth() && a.getDate() === b.getDate();
}

function startOfDay(date: Date): Date {
  return new Date(date.getFullYear(), date.getMonth(), date.getDate());
}

/** Whole local days from `from` to `to` (calendar days, DST-safe). */
export function daysBetween(from: Date, to: Date): number {
  return Math.round((startOfDay(to).getTime() - startOfDay(from).getTime()) / (24 * HOUR));
}

type Bucket =
  | { kind: 'now' }
  | { kind: 'minutes'; n: number }
  | { kind: 'hours'; n: number }
  | { kind: 'yesterday' }
  | { kind: 'days'; n: number }
  | { kind: 'date'; date: Date };

function bucket(date: Date, now: Date): Bucket {
  const elapsed = Math.max(now.getTime() - date.getTime(), 0);
  const minutes = Math.floor(elapsed / MINUTE);
  const hours = Math.floor(elapsed / HOUR);
  if (minutes < 1) return { kind: 'now' };
  if (minutes < 60) return { kind: 'minutes', n: minutes };
  if (sameDay(date, now) || hours < 6) return { kind: 'hours', n: hours };
  const days = daysBetween(date, now);
  if (days === 1) return { kind: 'yesterday' };
  if (days < 7) return { kind: 'days', n: Math.max(days, 2) };
  return { kind: 'date', date };
}

/** "26 nov.", with the year outside the current one. */
export function shortDate(date: Date, now: Date = new Date()): string {
  return new Intl.DateTimeFormat(LOCALE, {
    day: 'numeric',
    month: 'short',
    ...(date.getFullYear() === now.getFullYear() ? {} : { year: 'numeric' }),
  }).format(date);
}

/** A row's trailing age: "à l’instant", "4 min", "2 h", "hier", "3 j", "26 nov.". */
export function compactAge(date: Date, now: Date = new Date()): string {
  const age = commonCopy.age;
  const b = bucket(date, now);
  switch (b.kind) {
    case 'now':
      return age.now;
    case 'minutes':
      return age.minutes(b.n);
    case 'hours':
      return age.hours(b.n);
    case 'yesterday':
      return age.yesterday;
    case 'days':
      return age.days(b.n);
    case 'date':
      return shortDate(b.date, now);
  }
}

/** Freshness and footers: "il y a 4 min", "il y a 3 h", "hier", "il y a 3 j", "26 nov.". */
export function agoAge(date: Date, now: Date = new Date()): string {
  const age = commonCopy.age;
  const b = bucket(date, now);
  switch (b.kind) {
    case 'now':
      return age.now;
    case 'minutes':
      return age.agoMinutes(b.n);
    case 'hours':
      return age.agoHours(b.n);
    case 'yesterday':
      return age.yesterday;
    case 'days':
      return age.agoDays(b.n);
    case 'date':
      return shortDate(b.date, now);
  }
}

/** A span in banners: "2 h", "2 jours". */
export function duration(ms: number): string {
  const hours = Math.floor(ms / HOUR);
  if (hours < 24) return commonCopy.age.durationHours(Math.max(hours, 1));
  return commonCopy.age.durationDays(Math.floor(hours / 24));
}

/** "14:32". */
export function clock(date: Date): string {
  return new Intl.DateTimeFormat(LOCALE, { hour: '2-digit', minute: '2-digit' }).format(date);
}

/** "19 h 30", "9 h 00" (HubCore `Formatters.time`). */
export function timeOfDay(hour: number, minute: number): string {
  return `${hour} h ${String(minute).padStart(2, '0')}`;
}

/** "17 h 30", "9 h" (the sentence's `TodayText.time`: whole hours drop the minutes). */
export function spokenTime(hour: number, minute: number): string {
  return minute === 0 ? `${hour} h` : `${hour} h ${String(minute).padStart(2, '0')}`;
}

/** "jeudi 26 novembre", the kicker of Aujourd'hui. */
export function dayKicker(date: Date): string {
  return new Intl.DateTimeFormat(LOCALE, { weekday: 'long', day: 'numeric', month: 'long' }).format(date);
}

/** "aujourd’hui", "demain", "hier", or the weekday ("mardi") within the week around today. */
export function relativeDay(day: Date, now: Date = new Date()): string {
  const gap = daysBetween(now, day);
  if (gap === 0) return 'aujourd’hui';
  if (gap === 1) return 'demain';
  if (gap === -1) return 'hier';
  return new Intl.DateTimeFormat(LOCALE, { weekday: 'long' }).format(day);
}

/** A local `YYYY-MM-DD` as a date at midnight in the browser's time zone. */
function dayOf(day: string): Date {
  const [y, m, d] = day.split('-').map(Number);
  return new Date(y!, m! - 1, d!);
}

function capitalised(text: string): string {
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/** "24 novembre", and the year outside `today`'s (HubCore `Formatters.longDay`). */
export function longDay(day: string, today: Date = new Date()): string {
  const date = dayOf(day);
  return new Intl.DateTimeFormat(LOCALE, {
    day: 'numeric',
    month: 'long',
    ...(date.getFullYear() === today.getFullYear() ? {} : { year: 'numeric' }),
  }).format(date);
}

/** The end of a sentence: "aujourd’hui", "hier", "le 24 novembre" (`Formatters.onDay`). */
export function onDay(day: string, today: Date = new Date()): string {
  const gap = daysBetween(dayOf(day), today);
  if (gap === 0) return 'aujourd’hui';
  if (gap === 1) return 'hier';
  return `le ${longDay(day, today)}`;
}

/** "Aujourd’hui", "Hier", "Mardi 24 novembre", and the year outside `today`'s (`Formatters.dayTitle`). */
export function dayTitle(day: string, today: Date = new Date()): string {
  const date = dayOf(day);
  const gap = daysBetween(date, today);
  if (gap === 0) return 'Aujourd’hui';
  if (gap === 1) return 'Hier';
  return capitalised(
    new Intl.DateTimeFormat(LOCALE, {
      weekday: 'long',
      day: 'numeric',
      month: 'long',
      ...(date.getFullYear() === today.getFullYear() ? {} : { year: 'numeric' }),
    }).format(date),
  );
}

/**
 * A night, named by the evening it starts (`Formatters.nightTitle`): "Cette nuit" for last
 * night, "Nuit de samedi à dimanche" within the week, "Nuit du 24 novembre" before.
 */
export function nightTitle(night: string, today: Date = new Date()): string {
  const date = dayOf(night);
  const gap = daysBetween(date, today);
  if (gap <= 1) return 'Cette nuit';
  if (gap <= 6) {
    const weekday = new Intl.DateTimeFormat(LOCALE, { weekday: 'long' });
    const morning = new Date(date.getFullYear(), date.getMonth(), date.getDate() + 1);
    return `Nuit de ${weekday.format(date)} à ${weekday.format(morning)}`;
  }
  return `Nuit du ${longDay(night, today)}`;
}

/** A local `YYYY-MM-DD` read as that day (for `today` fields the hub sends). */
export function localDay(day: string): Date {
  return dayOf(day);
}

export interface ParsedMoment {
  date: Date;
  hasTime: boolean;
  hour: number;
  minute: number;
}

/** A local `YYYY-MM-DD` or `YYYY-MM-DD HH:MM`, read in the browser's time zone. */
export function parseMoment(text: string | null | undefined): ParsedMoment | null {
  if (!text) return null;
  const match = /^(\d{4})-(\d{2})-(\d{2})(?:[ T](\d{2}):(\d{2}))?$/.exec(text.trim());
  if (!match) return null;
  const [, y, mo, d, h, mi] = match;
  const hour = h === undefined ? 0 : Number(h);
  const minute = mi === undefined ? 0 : Number(mi);
  const date = new Date(Number(y), Number(mo) - 1, Number(d), hour, minute);
  return { date, hasTime: h !== undefined, hour, minute };
}

export function parseInstant(text: string | null | undefined): Date | null {
  if (!text) return null;
  const date = new Date(text);
  return Number.isNaN(date.getTime()) ? null : date;
}

/** "1 180" with a narrow no-break space, as French writes thousands. */
export function number(value: number, digits = 0): string {
  return new Intl.NumberFormat(LOCALE, { maximumFractionDigits: digits }).format(value);
}

/** "12:05" or "1:02:05", the elapsed time of a running item. */
export function elapsed(ms: number): string {
  const total = Math.max(0, Math.floor(ms / 1000));
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  const mm = String(m).padStart(h > 0 ? 2 : 1, '0');
  return h > 0 ? `${h}:${mm}:${String(s).padStart(2, '0')}` : `${mm}:${String(s).padStart(2, '0')}`;
}
