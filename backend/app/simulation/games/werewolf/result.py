from pydantic import BaseModel, Field


class WerewolfResult(BaseModel):
    simulation_id: str
    winner: str | None = None
    duration_days: int = Field(default=0, ge=0)
    mvp_seat: int | None = Field(default=None, ge=1)
    mvp_model: str | None = None
    reason: str = ""


def build_werewolf_result(engine) -> WerewolfResult:
    mvp_seat = _choose_mvp_seat(engine)
    mvp_model = None
    reason = "Game ended by win condition."
    if mvp_seat is not None:
        seat = engine.get_seat_by_number(mvp_seat)
        mvp_model = seat.ai_model or seat.provider or f"seat-{mvp_seat}"
        reason = _mvp_reason(engine, mvp_seat)
    return WerewolfResult(
        simulation_id=engine.simulation.id,
        winner=engine.game_state.winner,
        duration_days=engine.game_state.day_number,
        mvp_seat=mvp_seat,
        mvp_model=mvp_model,
        reason=reason,
    )


def _choose_mvp_seat(engine) -> int | None:
    winner = engine.game_state.winner
    if winner == "wolf":
        alive_wolves = [
            seat_number
            for seat_number in engine.game_state.alive_players
            if engine.game_state.roles.get(seat_number) == "werewolf"
        ]
        return alive_wolves[0] if alive_wolves else None
    if winner == "villager":
        alive_villagers = [
            seat_number
            for seat_number in engine.game_state.alive_players
            if engine.game_state.roles.get(seat_number) != "werewolf"
        ]
        return alive_villagers[0] if alive_villagers else None
    return None


def _mvp_reason(engine, seat_number: int) -> str:
    role = engine.game_state.roles.get(seat_number, "unknown")
    if role == "werewolf":
        return f"Seat {seat_number} survived and helped the wolf team control the vote."
    return f"Seat {seat_number} survived and helped the village team reach the win condition."
