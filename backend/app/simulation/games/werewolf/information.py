from app.simulation.games.werewolf.engine import WerewolfEngine
from app.simulation.models import InformationContext, SimulationEvent


class GodInformationService:
    def __init__(self, engine: WerewolfEngine) -> None:
        self.engine = engine

    def send_private_information(
        self,
        *,
        target_seat: int,
        message: str,
    ) -> SimulationEvent:
        seat = self.engine.get_seat_by_number(target_seat)
        self.engine.state.information.private_information.setdefault(
            seat.id,
            [],
        ).append(message)
        return self.engine.record_event(
            "GOD_PRIVATE_INFORMATION",
            {"target_seat": target_seat},
        )

    def read_for_seat(self, seat_number: int) -> InformationContext:
        seat = self.engine.get_seat_by_number(seat_number)
        return self.engine.visible_information_for_seat(seat.id)
