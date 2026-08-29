from typing import Any


PUBLIC_CHANNEL_ID = "public"
WOLF_CHANNEL_ID = "wolves"
ROLE_CHANNELS = {"seer", "witch", "guard"}


def channel_id_for_private_chat(chat_type: str, chat_id: str | None = None) -> str:
    if chat_type == "wolf":
        return WOLF_CHANNEL_ID
    if chat_type in ROLE_CHANNELS:
        return chat_type
    if chat_type.startswith("private:seat"):
        return chat_type
    if chat_type == "god_seat":
        return f"private:{chat_id or 'seat'}"
    return chat_id or chat_type


def build_channel_membership(engine: Any) -> dict[str, list[int]]:
    alive_or_known_seats = sorted(seat.seat_number for seat in engine.seats)
    roles = getattr(engine.game_state, "roles", {})
    membership: dict[str, list[int]] = {
        PUBLIC_CHANNEL_ID: alive_or_known_seats,
        WOLF_CHANNEL_ID: sorted(
            seat_number for seat_number, role_id in roles.items()
            if role_id == "werewolf"
        ),
    }
    for role_id in ROLE_CHANNELS:
        membership[role_id] = sorted(
            seat_number for seat_number, assigned_role in roles.items()
            if assigned_role == role_id
        )
    for seat in engine.seats:
        membership[f"private:seat{seat.seat_number}"] = [seat.seat_number]
    return membership


def ensure_channel_membership(engine: Any) -> dict[str, list[int]]:
    membership = build_channel_membership(engine)
    engine.channel_membership = membership
    return membership


def members_for_channel(engine: Any, channel_id: str) -> list[int]:
    membership = getattr(engine, "channel_membership", None)
    if membership is None:
        membership = ensure_channel_membership(engine)
    return list(membership.get(channel_id, []))
