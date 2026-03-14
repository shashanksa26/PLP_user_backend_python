"""
Library endpoints — browse the public course library (all completed courses)
and manage the user's saved/bookmarked courses.
"""

from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
import asyncpg

from app.database import get_pool
from app.dependencies import get_current_user
from app.models.schemas import (
    APIResponse,
    LibraryCourse,
    PaginatedResponse,
    SavedCourseItem,
)

router = APIRouter(prefix="/library", tags=["Library"])


# ── Public Course Library ───────────────────────────────────────────────────

@router.get(
    "",
    response_model=APIResponse,
    summary="Browse course library",
    description="Returns all completed courses across all users (public library). Supports search and category filter.",
)
async def browse_library(
    search: Optional[str] = Query(None, description="Search in title or description (fuzzy)"),
    category: Optional[str] = Query(None, description="Filter by category slug"),
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=100),
    user: dict = Depends(get_current_user),
):
    pool: asyncpg.Pool = get_pool()
    user_id = user["user_id"]
    offset = (page - 1) * limit

    conditions = ["c.status = 'completed'"]
    params: list = [user_id]  # $1 always = current user (for is_saved check)
    param_idx = 2

    if category:
        conditions.append(f"cc.slug = ${param_idx}")
        params.append(category)
        param_idx += 1

    if search:
        # Use ILIKE for search; pg_trgm index could accelerate this
        conditions.append(
            f"(c.title ILIKE ${param_idx} OR c.description ILIKE ${param_idx})"
        )
        params.append(f"%{search}%")
        param_idx += 1

    where_clause = " AND ".join(conditions)

    async with pool.acquire() as conn:
        # ── Count ──
        count_query = f"""
            SELECT COUNT(*)
            FROM courses c
            LEFT JOIN course_categories cc ON cc.category_id = c.category_id
            WHERE {where_clause}
        """
        total = await conn.fetchval(count_query, *params)

        # ── Fetch ──
        data_query = f"""
            SELECT
                c.course_id, c.title, c.description,
                cc.slug AS category_slug, cc.display_name AS category_name,
                c.duration_minutes, c.language,
                u.full_name AS creator_name,
                c.created_at,
                CASE WHEN sc.saved_id IS NOT NULL THEN TRUE ELSE FALSE END AS is_saved
            FROM courses c
            LEFT JOIN course_categories cc ON cc.category_id = c.category_id
            JOIN users u ON u.user_id = c.user_id
            LEFT JOIN saved_courses sc ON sc.course_id = c.course_id AND sc.user_id = $1
            WHERE {where_clause}
            ORDER BY c.created_at DESC
            LIMIT ${param_idx} OFFSET ${param_idx + 1}
        """
        params.extend([limit, offset])
        rows = await conn.fetch(data_query, *params)

    items = [
        LibraryCourse(
            course_id=r["course_id"],
            title=r["title"],
            description=r["description"],
            category_slug=r["category_slug"],
            category_name=r["category_name"],
            duration_minutes=r["duration_minutes"],
            language=r["language"],
            creator_name=r["creator_name"],
            created_at=r["created_at"],
            is_saved=r["is_saved"],
        )
        for r in rows
    ]

    paginated = PaginatedResponse[LibraryCourse](
        items=items,
        total=total,
        page=page,
        limit=limit,
        has_next=(page * limit) < total,
    )

    return APIResponse(data=paginated.model_dump(mode="json"))


# ── Saved / Bookmarked Courses ──────────────────────────────────────────────

@router.get(
    "/saved",
    response_model=APIResponse,
    summary="List saved courses",
    description="Returns the authenticated user's bookmarked/saved courses.",
)
async def list_saved_courses(
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=100),
    user: dict = Depends(get_current_user),
):
    pool: asyncpg.Pool = get_pool()
    user_id = user["user_id"]
    offset = (page - 1) * limit

    async with pool.acquire() as conn:
        total = await conn.fetchval(
            "SELECT COUNT(*) FROM saved_courses WHERE user_id = $1",
            user_id,
        )

        rows = await conn.fetch(
            """
            SELECT
                sc.saved_id, sc.course_id, sc.saved_at,
                c.title, c.description, c.duration_minutes, c.language, c.status,
                cc.slug AS category_slug, cc.display_name AS category_name,
                u.full_name AS creator_name
            FROM saved_courses sc
            JOIN courses c ON c.course_id = sc.course_id
            LEFT JOIN course_categories cc ON cc.category_id = c.category_id
            JOIN users u ON u.user_id = c.user_id
            WHERE sc.user_id = $1
            ORDER BY sc.saved_at DESC
            LIMIT $2 OFFSET $3
            """,
            user_id,
            limit,
            offset,
        )

    items = [
        SavedCourseItem(
            saved_id=r["saved_id"],
            course_id=r["course_id"],
            title=r["title"],
            description=r["description"],
            category_slug=r["category_slug"],
            category_name=r["category_name"],
            duration_minutes=r["duration_minutes"],
            language=r["language"],
            status=r["status"],
            creator_name=r["creator_name"],
            saved_at=r["saved_at"],
        )
        for r in rows
    ]

    paginated = PaginatedResponse[SavedCourseItem](
        items=items,
        total=total,
        page=page,
        limit=limit,
        has_next=(page * limit) < total,
    )

    return APIResponse(data=paginated.model_dump(mode="json"))


# ── Save / Unsave a Course ──────────────────────────────────────────────────

@router.post(
    "/save/{course_id}",
    response_model=APIResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Save a course",
    description="Bookmark a course to the user's saved list.",
)
async def save_course(
    course_id: UUID,
    user: dict = Depends(get_current_user),
):
    pool: asyncpg.Pool = get_pool()
    user_id = user["user_id"]

    async with pool.acquire() as conn:
        # Check course exists
        exists = await conn.fetchval(
            "SELECT 1 FROM courses WHERE course_id = $1",
            course_id,
        )
        if not exists:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Course not found.",
            )

        # Upsert (ignore if already saved)
        await conn.execute(
            """
            INSERT INTO saved_courses (user_id, course_id)
            VALUES ($1, $2)
            ON CONFLICT (user_id, course_id) DO NOTHING
            """,
            user_id,
            course_id,
        )

    return APIResponse(message="Course saved successfully.")


@router.delete(
    "/save/{course_id}",
    response_model=APIResponse,
    summary="Unsave a course",
    description="Remove a course from the user's saved list.",
)
async def unsave_course(
    course_id: UUID,
    user: dict = Depends(get_current_user),
):
    pool: asyncpg.Pool = get_pool()
    user_id = user["user_id"]

    async with pool.acquire() as conn:
        result = await conn.execute(
            "DELETE FROM saved_courses WHERE user_id = $1 AND course_id = $2",
            user_id,
            course_id,
        )

        if result == "DELETE 0":
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Saved course not found.",
            )

    return APIResponse(message="Course removed from saved list.")
