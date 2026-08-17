from app.simulation.games.werewolf.conversation import WerewolfConversationService
from app.simulation.games.werewolf.phase_controller import (
    GodPhaseTransition,
    WerewolfPhaseController,
)
from app.simulation.games.werewolf.private_chat import WerewolfPrivateChatService
from app.simulation.games.werewolf.voting import DiscussionOrder, VotingController


class WerewolfGodMode:
    """God hosted mode facade. Keeps hosted flow separate from auto runner."""

    def __init__(self, engine) -> None:
        self.engine = engine
        self.phase_controller = WerewolfPhaseController(engine)
        self.conversation = WerewolfConversationService(engine)
        self.private_chat = WerewolfPrivateChatService(engine)
        self.voting = VotingController(engine)

    def start(self) -> GodPhaseTransition:
        transition = self.phase_controller.start()
        self.conversation.system("God hosted mode started. Night begins.")
        return transition

    def advance(self) -> GodPhaseTransition:
        transition = self.phase_controller.advance()
        self._announce_phase(transition.current_phase)
        return transition

    def start_vote(
        self,
        *,
        start_seat: int | None = None,
        direction: str = "clockwise",
    ) -> DiscussionOrder:
        order = self.voting.start_vote(
            start_seat=start_seat,
            direction=direction,
        )
        self.conversation.add_message(
            message_type="ANNOUNCEMENT",
            content=f"Voting started. Order: {', '.join(str(seat) for seat in order.order)}.",
        )
        return order

    def add_last_word(
        self,
        *,
        seat_number: int,
        content: str,
    ):
        return self.conversation.add_message(
            message_type="LAST_WORD",
            speaker=f"Seat {seat_number}",
            seat_number=seat_number,
            content=content,
        )

    def _announce_phase(self, phase: str) -> None:
        announcements = {
            "DAY_ANNOUNCEMENT": "Day breaks. God may announce deaths.",
            "DISCUSSION": "Discussion begins.",
            "VOTING": "Voting begins.",
            "LAST_WORD": "Executed player may give last words.",
            "SHERIFF_SIGNUP": "Sheriff campaign signup begins.",
            "SHERIFF_SPEECH": "Sheriff candidate speeches begin.",
            "SHERIFF_VOTING": "Sheriff voting begins.",
            "SHERIFF_RESULT": "Sheriff result is ready.",
            "SHERIFF_BADGE_DECISION": "Sheriff must decide whether to transfer or destroy the badge.",
            "GAME_END": "Game ended.",
        }
        if phase in announcements:
            self.conversation.announcement(announcements[phase])
