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
