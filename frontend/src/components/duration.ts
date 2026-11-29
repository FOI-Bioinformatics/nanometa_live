// The run time as the page words it. One definition in Python for each text
// (format_duration in app/utils/previous_run.py, the Run Time figure; and
// waiting_elapsed_label in viewmodels/dashboard.py, the waiting banner),
// reproduced here and tested against tests/fixtures/api/rules.duration_label.json.

/** Python's divmod: the quotient rounded toward minus infinity. */
function divmod(n: number, d: number): [number, number] {
  const q = Math.floor(n / d)
  return [q, n - q * d]
}

/** Python's f"{n:02d}": at least two characters, the sign counted. */
function pad2(n: number): string {
  return n < 0 ? `-${String(-n)}` : String(n).padStart(2, '0')
}

/** "HH:MM:SS" of whole seconds (truncated toward zero), or "--:--:--" when unknown. */
export function durationClock(seconds: number | null): string {
  if (seconds === null || !Number.isFinite(seconds)) return '--:--:--'
  const [hours, rest] = divmod(Math.trunc(seconds), 3600)
  const [minutes, secs] = divmod(rest, 60)
  return `${pad2(hours)}:${pad2(minutes)}:${pad2(secs)}`
}

/** "1m 05s" of whole seconds (truncated); a negative time reads "0m 00s". */
export function elapsedLabel(seconds: number): string {
  const [minutes, secs] = divmod(Math.max(0, Math.trunc(seconds)), 60)
  return `${minutes}m ${pad2(secs)}s`
}
