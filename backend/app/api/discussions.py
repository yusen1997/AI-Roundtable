from fastapi import APIRouter, HTTPException

from app.database.memory import get_discussion


router = APIRouter(
    prefix="/api/discussions",
    tags=["Discussions"],
)


@router.get("/{discussion_id}")
async def get_discussion_by_id(
    discussion_id: str,
):

    discussion = get_discussion(
        discussion_id
    )

    if discussion is None:
        raise HTTPException(
            status_code=404,
            detail=(
                "Discussion not found.\n"
                "未找到该讨论。"
            ),
        )

    return discussion
