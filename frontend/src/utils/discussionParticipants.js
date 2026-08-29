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

export function missingModelSeatLabels(participants, labels = {}) {
  return participants
    .map((participant, index) => ({
      seatNumber: index + 1,
      isModerator: participant.personaType === "moderator",
      hasModel: Boolean(participant.modelId),
    }))
    .filter((seat) => !seat.hasModel)
    .map((seat) => (
      seat.isModerator
        ? (labels.moderatorSeatMissingModel || "Seat {seat} (Moderator) has no model.").replace("{seat}", seat.seatNumber)
        : (labels.seatMissingModel || "Seat {seat} has no model.").replace("{seat}", seat.seatNumber)
    ));
}

export function buildMissingModelMessage(participants, labels = {}) {
  const missingSeats = missingModelSeatLabels(participants, labels);
  if (!missingSeats.length) return "";
  return [
    labels.assignModelToEverySeat || "Please assign a model to every seat before starting.",
    ...missingSeats,
  ].join("\n");
}
