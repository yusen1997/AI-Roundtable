from app.models.discussion import Discussion


discussions: dict[str, Discussion] = {}


def save_discussion(
    discussion: Discussion,
):
    discussions[discussion.id] = discussion



def get_discussion(
    discussion_id: str,
):
    return discussions.get(
        discussion_id
    )