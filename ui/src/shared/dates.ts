/** Days arrive as "2027-01-20" and mean the same day everywhere, so they are read as UTC. */

const DAY = 86_400_000;

const read = (day: string) => new Date(`${day}T00:00:00Z`).getTime();

export const plusDays = (day: string, n: number) =>
  new Date(read(day) + n * DAY).toISOString().slice(0, 10);

export const daysBetween = (from: string, to: string) => Math.round((read(to) - read(from)) / DAY);

const dayFormat = new Intl.DateTimeFormat("en-US", { dateStyle: "medium", timeZone: "UTC" });
export const showDay = (day: string) => dayFormat.format(read(day));

const timeFormat = new Intl.DateTimeFormat("en-US", { dateStyle: "medium", timeStyle: "short" });
export const showTime = (moment: string) => timeFormat.format(new Date(moment));

export function fromToday(today: string, day: string): string {
  const n = daysBetween(today, day);
  if (n === 0) return "today";
  if (n === 1) return "tomorrow";
  if (n > 0) return `in ${n} days`;
  return n === -1 ? "yesterday" : `${-n} days ago`;
}
