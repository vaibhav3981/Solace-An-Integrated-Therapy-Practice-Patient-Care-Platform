const DAYS = ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"];
const TIMES = Array.from({ length: 13 }, (_, index) => `${String(index + 8).padStart(2, "0")}:00`);

export const AVAILABLE_SLOTS = DAYS.flatMap((day) => TIMES.map((time) => `${day}_${time}`));

export function parseAvailability(value) {
  if (!value) return [];
  if (Array.isArray(value)) return value;
  try {
    const parsed = JSON.parse(value);
    return Array.isArray(parsed) ? parsed.filter((slot) => typeof slot === "string") : [];
  } catch {
    return [];
  }
}

export function AvailabilityEditor({ value, onChange, single = false, label = "Weekly availability" }) {
  const selected = single ? (value || "") : parseAvailability(value);

  function update(event) {
    if (single) {
      onChange(event.target.value);
      return;
    }
    const next = Array.from(event.target.selectedOptions, (option) => option.value);
    onChange(next.length ? JSON.stringify(next) : "");
  }

  return (
    <div className="field">
      <label>{label}</label>
      <select multiple={!single} value={selected} onChange={update} size={single ? undefined : 6}>
        {single && <option value="">Select a weekly slot…</option>}
        {AVAILABLE_SLOTS.map((slot) => <option key={slot} value={slot}>{slot.replace("_", " · ")}</option>)}
      </select>
      {!single && <span className="field-help">Hold Command/Ctrl to select more than one canonical weekly slot.</span>}
    </div>
  );
}

export default AvailabilityEditor;
