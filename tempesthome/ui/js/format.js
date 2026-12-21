// Dates and times in the format chosen in the settings.

export function formatDate(date, settings) {
  if (settings.date_format === 'iso') {
    const pad = (n) => String(n).padStart(2, '0');
    return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
  }
  const weekday = date.toLocaleDateString('en-US', { weekday: 'long' });
  const month = date.toLocaleDateString('en-US', { month: 'long' });
  return settings.date_format === 'weekday-month-day'
    ? `${weekday}, ${month} ${date.getDate()}`
    : `${weekday}, ${date.getDate()} ${month}`;
}

export function formatTime(date, settings, seconds = false) {
  return date.toLocaleTimeString(settings.time_format === '12h' ? 'en-US' : 'en-GB',
    { hour: '2-digit', minute: '2-digit', second: seconds ? '2-digit' : undefined, hour12: settings.time_format === '12h' });
}

export function greeting(date) {
  const hour = date.getHours();
  if (hour < 5) return 'Good night';
  if (hour < 12) return 'Good morning';
  if (hour < 18) return 'Good afternoon';
  return 'Good evening';
}

// Local calendar dates as YYYY-MM-DD. (toISOString would give UTC and move dates near midnight.)
const pad = (n) => String(n).padStart(2, '0');
export const isoDay = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
export const isoMoment = (d) => `${isoDay(d)}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
export const today = () => isoDay(new Date());

/** "2026-12-18" or "2026-12-18T19:30" as a local Date. */
export function parseLocal(text) {
  const [y, m, d] = text.slice(0, 10).split('-').map(Number);
  const [hh, mm] = text.length > 10 ? text.slice(11, 16).split(':').map(Number) : [0, 0];
  return new Date(y, m - 1, d, hh, mm);
}

export function addDays(day, n) {
  const d = parseLocal(day);
  d.setDate(d.getDate() + n);
  return isoDay(d);
}

export function daysBetween(a, b) {
  return Math.round((parseLocal(b) - parseLocal(a)) / 86400000);
}

/** A short date in the chosen format: "Fri 18 Dec", "Fri, Dec 18" or "2026-12-18". */
export function shortDate(day, settings, weekday = true) {
  const d = typeof day === 'string' ? parseLocal(day) : day;
  if (settings.date_format === 'iso') return isoDay(d);
  const wd = weekday ? `${d.toLocaleDateString('en-US', { weekday: 'short' })}${settings.date_format === 'weekday-month-day' ? ',' : ''} ` : '';
  const month = d.toLocaleDateString('en-US', { month: 'short' });
  return settings.date_format === 'weekday-month-day' ? `${wd}${month} ${d.getDate()}` : `${wd}${d.getDate()} ${month}`;
}

/** "Today", "Tomorrow", "Yesterday" or the short date. */
export function relativeDay(day, settings) {
  const diff = daysBetween(today(), day);
  if (diff === 0) return 'Today';
  if (diff === 1) return 'Tomorrow';
  if (diff === -1) return 'Yesterday';
  return shortDate(day, settings);
}

export function timeOf(moment, settings) {
  return formatTime(parseLocal(moment), settings);
}
