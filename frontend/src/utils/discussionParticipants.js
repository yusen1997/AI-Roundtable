export const DEFAULT_DISCUSSION_SEAT_COUNT = 4;
export const DEFAULT_MODERATOR_SEAT_INDEX = DEFAULT_DISCUSSION_SEAT_COUNT - 1;

export function createDiscussionParticipant({
  modelId = null,
  temperature = 0.7,
  personaType = "analyst",
  customInstruction = "",
} = {}) {
  return {
    modelId,
    temperature,
    personaType,
    customInstruction,
  };
}

export function createDefaultDiscussionParticipants() {
  return Array.from({ length: DEFAULT_DISCUSSION_SEAT_COUNT }, (_, index) =>
    createDiscussionParticipant({
      personaType: index === DEFAULT_MODERATOR_SEAT_INDEX ? "moderator" : "analyst",
    }),
  );
}

export function missingModelSeatLabels(participants) {
  return participants
    .map((participant, index) => ({
      seatNumber: index + 1,
      isModerator: participant.personaType === "moderator",
      hasModel: Boolean(participant.modelId),
    }))
    .filter((seat) => !seat.hasModel)
    .map((seat) => (
      seat.isModerator
        ? `Seat ${seat.seatNumber} (Moderator) has no model.`
        : `Seat ${seat.seatNumber} has no model.`
    ));
}

export function buildMissingModelMessage(participants) {
  const missingSeats = missingModelSeatLabels(participants);
  if (!missingSeats.length) return "";
  return [
    "Please assign a model to every seat before starting.",
    "开始讨论前，请为所有席位选择 AI 模型。",
    ...missingSeats,
  ].join("\n");
}
