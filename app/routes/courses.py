"""
Course endpoints — list and detail views for the authenticated user's courses.
Supports filtering by status, category, and pagination.
"""

from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
import asyncpg

from app.database import get_pool
from app.dependencies import get_current_user
from app.models.schemas import (
    APIResponse,
    CertificateInfo,
    CourseContentSection,
    CourseDetail,
    CourseListItem,
    CourseProgressInfo,
    PaginatedResponse,
    QuizInfo,
)

router = APIRouter(prefix="/courses", tags=["Courses"])


@router.get(
    "",
    response_model=APIResponse,
    summary="List user's courses",
    description="Returns paginated courses belonging to the authenticated user with optional filters.",
)
async def list_courses(
    status_filter: Optional[str] = Query(None, alias="status", description="Filter by course status: pending, generating, completed, failed, expired"),
    category: Optional[str] = Query(None, description="Filter by category slug"),
    search: Optional[str] = Query(None, description="Search in title or description"),
    page: int = Query(1, ge=1, description="Page number"),
    limit: int = Query(20, ge=1, le=100, description="Items per page"),
    user: dict = Depends(get_current_user),
):
    pool: asyncpg.Pool = get_pool()
    user_id = user["user_id"]
    offset = (page - 1) * limit

    # ── Build dynamic WHERE clauses ──
    conditions = ["c.user_id = $1"]
    params: list = [user_id]
    param_idx = 2

    if status_filter:
        conditions.append(f"c.status = ${param_idx}::course_status_type")
        params.append(status_filter)
        param_idx += 1

    if category:
        conditions.append(f"cc.slug = ${param_idx}")
        params.append(category)
        param_idx += 1

    if search:
        conditions.append(
            f"(c.title ILIKE ${param_idx} OR c.description ILIKE ${param_idx})"
        )
        params.append(f"%{search}%")
        param_idx += 1

    where_clause = " AND ".join(conditions)

    async with pool.acquire() as conn:
        # ── Count total ──
        count_query = f"""
            SELECT COUNT(*)
            FROM courses c
            LEFT JOIN course_categories cc ON cc.category_id = c.category_id
            WHERE {where_clause}
        """
        total = await conn.fetchval(count_query, *params)

        # ── Fetch page ──
        data_query = f"""
            SELECT
                c.course_id, c.title, c.description,
                cc.slug AS category_slug, cc.display_name AS category_name,
                c.duration_minutes, c.language, c.status,
                c.created_at, c.expires_at,
                cp.progress_percentage, cp.completed,
                CASE WHEN sc.saved_id IS NOT NULL THEN TRUE ELSE FALSE END AS is_saved
            FROM courses c
            LEFT JOIN course_categories cc ON cc.category_id = c.category_id
            LEFT JOIN course_progress cp ON cp.course_id = c.course_id AND cp.user_id = $1
            LEFT JOIN saved_courses sc ON sc.course_id = c.course_id AND sc.user_id = $1
            WHERE {where_clause}
            ORDER BY c.created_at DESC
            LIMIT ${param_idx} OFFSET ${param_idx + 1}
        """
        params.extend([limit, offset])
        rows = await conn.fetch(data_query, *params)

    items = [
        CourseListItem(
            course_id=r["course_id"],
            title=r["title"],
            description=r["description"],
            category_slug=r["category_slug"],
            category_name=r["category_name"],
            duration_minutes=r["duration_minutes"],
            language=r["language"],
            status=r["status"],
            progress_percentage=float(r["progress_percentage"]) if r["progress_percentage"] is not None else None,
            completed=r["completed"],
            created_at=r["created_at"],
            expires_at=r["expires_at"],
            is_saved=r["is_saved"],
        )
        for r in rows
    ]

    paginated = PaginatedResponse[CourseListItem](
        items=items,
        total=total,
        page=page,
        limit=limit,
        has_next=(page * limit) < total,
    )

    return APIResponse(data=paginated.model_dump(mode="json"))


@router.get(
    "/{course_id}",
    response_model=APIResponse,
    summary="Get course detail",
    description="Returns full course detail including content sections, progress, quizzes, and certificate.",
)
async def get_course_detail(
    course_id: UUID,
    user: dict = Depends(get_current_user),
):
    pool: asyncpg.Pool = get_pool()
    user_id = user["user_id"]

    async with pool.acquire() as conn:
        # ── Course base ──
        course_row = await conn.fetchrow(
            """
            SELECT
                c.course_id, c.title, c.description, c.search_query,
                cc.slug AS category_slug, cc.display_name AS category_name,
                c.duration_minutes, c.language, c.status,
                c.created_at, c.expires_at,
                CASE WHEN sc.saved_id IS NOT NULL THEN TRUE ELSE FALSE END AS is_saved
            FROM courses c
            LEFT JOIN course_categories cc ON cc.category_id = c.category_id
            LEFT JOIN saved_courses sc ON sc.course_id = c.course_id AND sc.user_id = $2
            WHERE c.course_id = $1 AND c.user_id = $2
            """,
            course_id,
            user_id,
        )

        if course_row is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Course not found or access denied.",
            )

        # ── Content sections ──
        content_rows = await conn.fetch(
            """
            SELECT content_id, section_type, section_order,
                   text_content, thumbnail_url, video_url, audio_url,
                   duration_seconds
            FROM course_content
            WHERE course_id = $1
            ORDER BY section_order
            """,
            course_id,
        )

        content = [
            CourseContentSection(
                content_id=r["content_id"],
                section_type=r["section_type"],
                section_order=r["section_order"],
                text_content=r["text_content"],
                thumbnail_url=r["thumbnail_url"],
                video_url=r["video_url"],
                audio_url=r["audio_url"],
                duration_seconds=r["duration_seconds"],
            )
            for r in content_rows
        ]

        # ── Progress ──
        progress_row = await conn.fetchrow(
            """
            SELECT current_section, progress_percentage, completed,
                   last_accessed_at, completed_at
            FROM course_progress
            WHERE course_id = $1 AND user_id = $2
            """,
            course_id,
            user_id,
        )

        progress = None
        if progress_row:
            progress = CourseProgressInfo(
                current_section=progress_row["current_section"],
                progress_percentage=float(progress_row["progress_percentage"]),
                completed=progress_row["completed"],
                last_accessed_at=progress_row["last_accessed_at"],
                completed_at=progress_row["completed_at"],
            )

        # ── Quizzes ──
        quiz_rows = await conn.fetch(
            """
            SELECT q.quiz_id, q.title, q.passing_score, q.time_limit_minutes,
                   (SELECT COUNT(*) FROM quiz_questions qq WHERE qq.quiz_id = q.quiz_id) AS total_questions
            FROM quizzes q
            WHERE q.course_id = $1
            """,
            course_id,
        )

        quizzes = [
            QuizInfo(
                quiz_id=r["quiz_id"],
                title=r["title"],
                passing_score=r["passing_score"],
                time_limit_minutes=r["time_limit_minutes"],
                total_questions=r["total_questions"],
            )
            for r in quiz_rows
        ]

        # ── Certificate ──
        cert_row = await conn.fetchrow(
            """
            SELECT certificate_id, certificate_number, certificate_url, issued_at
            FROM certificates
            WHERE course_id = $1 AND user_id = $2
            """,
            course_id,
            user_id,
        )

        certificate = None
        if cert_row:
            certificate = CertificateInfo(
                certificate_id=cert_row["certificate_id"],
                certificate_number=cert_row["certificate_number"],
                certificate_url=cert_row["certificate_url"],
                issued_at=cert_row["issued_at"],
            )

    detail = CourseDetail(
        course_id=course_row["course_id"],
        title=course_row["title"],
        description=course_row["description"],
        search_query=course_row["search_query"],
        category_slug=course_row["category_slug"],
        category_name=course_row["category_name"],
        duration_minutes=course_row["duration_minutes"],
        language=course_row["language"],
        status=course_row["status"],
        created_at=course_row["created_at"],
        expires_at=course_row["expires_at"],
        content=content,
        progress=progress,
        quizzes=quizzes,
        certificate=certificate,
        is_saved=course_row["is_saved"],
    )

    return APIResponse(data=detail.model_dump(mode="json"))
