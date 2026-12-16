const IST = 'Asia/Kolkata';

export const timeLabel = (value: string | number | Date) =>
  new Intl.DateTimeFormat('en-IN', { hour: 'numeric', minute: '2-digit', hour12: true, timeZone: IST }).format(new Date(value));

export const hourLabel = (value: string | number | Date) =>
  new Intl.DateTimeFormat('en-IN', { hour: 'numeric', hour12: true, timeZone: IST }).format(new Date(value));

export const dateLabel = (value: string | number | Date) =>
  new Intl.DateTimeFormat('en-IN', { weekday: 'long', day: 'numeric', month: 'long', timeZone: IST }).format(new Date(value));

export const durationLabel = (minutes: number) =>
  minutes >= 60 ? `${Math.floor(minutes / 60)}h${minutes % 60 ? ` ${minutes % 60}m` : ''}` : `${minutes}m`;

export const istHour = (value: string | number | Date) =>
  Number(new Intl.DateTimeFormat('en-IN', { hour: '2-digit', hourCycle: 'h23', timeZone: IST }).format(new Date(value)));

export const count = (value: number) => value.toLocaleString('en-IN');
