const TERMINAL_EVENT_TYPES = new Set([
  "PLAYER_SPEECH",
  "AI_GENERATION_FAILED",
  "AI_GENERATION_COMPLETED",
  "HUMAN_TURN_WAITING",
]);

const THINKING_EVENT_TYPES = new Set([
  "AI_THINKING",
  "AI_GENERATING",
]);

function eventTime(event) {
  const timestamp = Date.parse(event?.timestamp || "");
  return Number.isFinite(timestamp) ? timestamp : 0;
}

export function activeThinkingSeatNumbers(events = [], localThinkingSeats = []) {
  const active = new Set((localThinkingSeats || []).map(Number).filter(Boolean));

  for (const event of events || []) {
    const seatNumber = Number(event?.payload?.seat_number || 0);
    if (!seatNumber) continue;
    if (THINKING_EVENT_TYPES.has(event.event_type)) {
      const laterTerminal = (events || []).some((candidate) => (
        TERMINAL_EVENT_TYPES.has(candidate.event_type)
        && Number(candidate?.payload?.seat_number || 0) === seatNumber
        && eventTime(candidate) >= eventTime(event)
      ));
      if (!laterTerminal) active.add(seatNumber);
    }
    if (TERMINAL_EVENT_TYPES.has(event.event_type)) {
      active.delete(seatNumber);
    }
  }

  return [...active].sort((a, b) => a - b);
}
