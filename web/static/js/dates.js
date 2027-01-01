// Dates are "YYYY-MM-DD" text and times are "HH:MM" text, in the student's own
// time zone. Day arithmetic uses UTC inside so it can never slip by a day.

let zone = "Asia/Kolkata";
let offset = 0; // server time minus this device's time

export function setClock(settings) {
  zone = settings.timezone;
  offset = Date.parse(settings.now) - Date.now();
}

export const nowMs = () => Date.now() + offset;

// "2026-01-05 10:30" for the student's zone, whatever zone the device is in.
const local = () => new Intl.DateTimeFormat("sv-SE", { timeZone: zone, dateStyle: "short", timeStyle: "short" }).format(nowMs());
export const today = () => local().slice(0, 10);
export const nowTime = () => local().slice(11, 16);

const utc = (date) => new Date(`${date}T00:00:00Z`);
const text = (d) => d.toISOString().slice(0, 10);

export function addDays(date, count) {
  const d = utc(date);
  d.setUTCDate(d.getUTCDate() + count);
  return text(d);
}
export function addMonths(date, count) {
  const d = utc(date);
  const day = d.getUTCDate();
  d.setUTCDate(1);
  d.setUTCMonth(d.getUTCMonth() + count);
  const last = new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth() + 1, 0)).getUTCDate();
  d.setUTCDate(Math.min(day, last));
  return text(d);
}
export const weekday = (date) => (utc(date).getUTCDay() + 6) % 7; // 0 = Monday
export const monday = (date) => addDays(date, -weekday(date));
export const firstOfMonth = (date) => `${date.slice(0, 7)}-01`;
export const calendarLimit = () => addMonths(today(), 24);
export const firstCalendarDate = "2000-01-01";

export const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
const show = (date, options) => new Intl.DateTimeFormat("en-GB", { timeZone: "UTC", ...options }).format(utc(date));
export const sayDay = (date) => show(date, { weekday: "short", day: "numeric", month: "short" });
export const sayLongDay = (date) => show(date, { weekday: "long", day: "numeric", month: "long" });
export const sayDate = (date) => show(date, { day: "numeric", month: "short", year: "numeric" });
export const sayMonth = (date) => show(date, { month: "long", year: "numeric" });
export const dayNumber = (date) => Number(date.slice(8));

export function sayTime(time) {
  const [h, m] = time.split(":").map(Number);
  return `${h % 12 || 12}:${String(m).padStart(2, "0")} ${h < 12 ? "am" : "pm"}`;
}
export function sayMinutes(count) {
  const h = Math.floor(count / 60), m = count % 60;
  return [h && `${h} h`, (m || !h) && `${m} min`].filter(Boolean).join(" ");
}
export const toMinutes = (time) => Number(time.slice(0, 2)) * 60 + Number(time.slice(3));
export const toTime = (n) => `${String(Math.floor(n / 60)).padStart(2, "0")}:${String(n % 60).padStart(2, "0")}`;
