export function assignModerator(participants, index) {
  const selected = participants[index];
  if (!selected) return;
  for (const participant of participants) {
    if (participant.personaType === "moderator") participant.personaType = "analyst";
  }
  selected.personaType = "moderator";
  participants.splice(index, 1);
  participants.push(selected);
}

export function ensureModeratorLast(participants) {
  if (!participants.length) return;
  const moderatorIndexes = participants
    .map((participant, index) => participant.personaType === "moderator" ? index : -1)
    .filter((index) => index >= 0);

  if (!moderatorIndexes.length) {
    participants[participants.length - 1].personaType = "moderator";
    return;
  }

  const moderatorIndex = moderatorIndexes[0];
  for (const extraIndex of moderatorIndexes.slice(1)) {
    participants[extraIndex].personaType = "analyst";
  }
  if (moderatorIndex !== participants.length - 1) {
    const [moderator] = participants.splice(moderatorIndex, 1);
    participants.push(moderator);
  }
}

export function insertBeforeModerator(participants, participant) {
  ensureModeratorLast(participants);
  const moderatorIndex = participants.findIndex(
    (item) => item.personaType === "moderator",
  );
  participants.splice(
    moderatorIndex >= 0 ? moderatorIndex : participants.length,
    0,
    participant,
  );
}
