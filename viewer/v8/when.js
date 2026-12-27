// "… tomorrow", "… tonight at nine", "… in 20 minutes", "… on Friday at 5pm": when a reminder is due. Written for this project. Text in, a time out.
const DAYS = ["sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday"];
const UNIT = { m: 60e3, h: 3600e3, d: 86400e3 };

/** -> { due: milliseconds, label: how to say it } or { due: null, label: "" } */
export function when(text, now = new Date()) {
  const said = text.toLowerCase(), has = (word) => new RegExp(`\\b(?:${word})\\b`).test(said);
  const clock = said.match(/\bat (\d{1,2})(?::(\d{2}))?\s*(am|pm)?\b/), clockSaid = clock && `at ${clock[1]}${clock[2] ? `:${clock[2]}` : ""}${clock[3] || ""}`;
  /** That day, at the time that was said, or at the usual hour. "at 5" is the afternoon, "at 9" the morning, and tonight every hour is an evening one. */
  const on = (days, usual, evening) => {
    let hour = usual, minute = 0;
    if (clock) {
      hour = +clock[1] % (clock[3] ? 12 : 24); minute = +(clock[2] || 0);
      if (clock[3] === "pm" || (!clock[3] && (hour < 8 || (evening && hour <= 12)))) hour += 12;
      if (evening && hour < 6) hour += 24;                                // "tonight at 1am" is after midnight
    }
    return new Date(now.getFullYear(), now.getMonth(), now.getDate() + days, hour, minute);
  };
  const answer = (date, label) => ({ due: date.getTime(), label: clock && label !== clockSaid ? `${label} ${clockSaid}` : label });

  if (has("tomorrow")) return answer(on(1, has("morning") ? 9 : has("afternoon") ? 14 : has("evening|night") ? 19 : 9), "tomorrow");
  if (has("tonight")) return answer(on(0, 20, true), "tonight");
  if (has("next week")) return answer(on(7, 9), "next week");
  const wait = said.match(/\bin (\d+)\s*(minutes?|mins?|hours?|hrs?|days?)\b/);
  if (wait) return answer(new Date(now.getTime() + wait[1] * UNIT[wait[2][0]]), `in ${wait[1]} ${wait[2]}`);
  const day = said.match(new RegExp(`\\bon (${DAYS.join("|")})\\b`));
  if (day) return answer(on((DAYS.indexOf(day[1]) - now.getDay() + 7) % 7 || 7, 9), day[1][0].toUpperCase() + day[1].slice(1));
  if (!clock) return { due: null, label: "" };
  return answer(on(on(0) <= now ? 1 : 0), clockSaid);
}
