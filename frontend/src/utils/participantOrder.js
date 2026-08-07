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

export function insertBeforeModerator(participants, participant) {
  const moderatorIndex = participants.findIndex(
    (item) => item.personaType === "moderator",
  );
  participants.splice(
    moderatorIndex >= 0 ? moderatorIndex : participants.length,
    0,
    participant,
  );
}
