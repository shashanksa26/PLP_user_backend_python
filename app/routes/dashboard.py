"""
Dashboard endpoint — returns a combined overview of the authenticated user's
profile, subscription, credit wallet, usage stats, and recent courses.
"""

from fastapi import APIRouter, Depends
import asyncpg

from app.database import get_pool
from app.dependencies import get_current_user
from app.models.schemas import (
    APIResponse,
    CourseListItem,
    CreditWalletInfo,
    DashboardResponse,
    DashboardStats,
    SubscriptionInfo,
    SubscriptionUsageInfo,
    UserProfile,
)

router = APIRouter(prefix="/dashboard", tags=["Dashboard"])


@router.get(
    "",
    response_model=APIResponse,
    summary="Get user dashboard",
    description="Returns combined profile, subscription, wallet, stats, and recent courses.",
)
async def get_dashboard(user: dict = Depends(get_current_user)):
    pool: asyncpg.Pool = get_pool()
    user_id = user["user_id"]

    async with pool.acquire() as conn:
        # ── 1. Profile ──
        profile_row = await conn.fetchrow(
            """
            SELECT
                u.user_id, u.email, u.full_name, u.auth_method,
                u.email_verified, u.created_at,
                up.first_name, up.last_name, up.bio, up.profile_url,
                up.country, up.date_of_birth
            FROM users u
            LEFT JOIN user_profiles up ON up.user_id = u.user_id
            WHERE u.user_id = $1
            """,
            user_id,
        )

        profile = UserProfile(
            user_id=profile_row["user_id"],
            email=profile_row["email"],
            full_name=profile_row["full_name"],
            first_name=profile_row["first_name"],
            last_name=profile_row["last_name"],
            bio=profile_row["bio"],
            profile_url=profile_row["profile_url"],
            country=profile_row["country"],
            date_of_birth=profile_row["date_of_birth"],
            auth_method=profile_row["auth_method"],
            email_verified=profile_row["email_verified"],
            created_at=profile_row["created_at"],
        )

        # ── 2. Subscription ──
        sub_row = await conn.fetchrow(
            """
            SELECT
                s.subscription_id, s.plan_type, s.status,
                s.current_period_start, s.current_period_end,
                s.cancel_at_period_end,
                pp.plan_name, pp.display_name,
                pp.courses_per_month_limit, pp.max_course_duration_minutes,
                pp.save_content_enabled, pp.voice_change_enabled,
                pp.pdf_export_enabled
            FROM subscriptions s
            JOIN pricing_plans pp ON pp.plan_id = s.plan_id
            WHERE s.user_id = $1
            ORDER BY s.created_at DESC
            LIMIT 1
            """,
            user_id,
        )

        subscription = None
        if sub_row:
            subscription = SubscriptionInfo(
                subscription_id=sub_row["subscription_id"],
                plan_name=sub_row["plan_name"],
                display_name=sub_row["display_name"],
                plan_type=sub_row["plan_type"],
                status=sub_row["status"],
                current_period_start=sub_row["current_period_start"],
                current_period_end=sub_row["current_period_end"],
                cancel_at_period_end=sub_row["cancel_at_period_end"],
                courses_per_month_limit=sub_row["courses_per_month_limit"],
                max_course_duration_minutes=sub_row["max_course_duration_minutes"],
                save_content_enabled=sub_row["save_content_enabled"],
                voice_change_enabled=sub_row["voice_change_enabled"],
                pdf_export_enabled=sub_row["pdf_export_enabled"],
            )

        # ── 3. Credit Wallet ──
        wallet_row = await conn.fetchrow(
            """
            SELECT wallet_id, current_balance, lifetime_earned, lifetime_spent
            FROM credit_wallets
            WHERE user_id = $1
            """,
            user_id,
        )

        credit_wallet = None
        if wallet_row:
            credit_wallet = CreditWalletInfo(
                wallet_id=wallet_row["wallet_id"],
                current_balance=float(wallet_row["current_balance"]),
                lifetime_earned=float(wallet_row["lifetime_earned"]),
                lifetime_spent=float(wallet_row["lifetime_spent"]),
            )

        # ── 4. Subscription Usage (current month) ──
        usage_row = await conn.fetchrow(
            """
            SELECT su.courses_generated, su.total_minutes_used, su.month
            FROM subscription_usage su
            JOIN subscriptions s ON s.subscription_id = su.subscription_id
            WHERE su.user_id = $1
            ORDER BY su.month DESC
            LIMIT 1
            """,
            user_id,
        )

        usage = None
        if usage_row:
            usage = SubscriptionUsageInfo(
                courses_generated=usage_row["courses_generated"],
                total_minutes_used=usage_row["total_minutes_used"],
                month=str(usage_row["month"]) if usage_row["month"] else None,
            )

        # ── 5. Stats ──
        stats_row = await conn.fetchrow(
            """
            SELECT
                (SELECT COUNT(*) FROM courses WHERE user_id = $1) AS total_courses,
                (SELECT COUNT(*) FROM course_progress WHERE user_id = $1 AND completed = TRUE) AS completed_courses,
                (SELECT COUNT(*) FROM course_progress WHERE user_id = $1 AND completed = FALSE) AS in_progress_courses,
                (SELECT COUNT(*) FROM certificates WHERE user_id = $1) AS certificates_earned,
                (SELECT COUNT(*) FROM saved_courses WHERE user_id = $1) AS saved_courses
            """,
            user_id,
        )

        stats = DashboardStats(
            total_courses=stats_row["total_courses"],
            completed_courses=stats_row["completed_courses"],
            in_progress_courses=stats_row["in_progress_courses"],
            certificates_earned=stats_row["certificates_earned"],
            saved_courses=stats_row["saved_courses"],
        )

        # ── 6. Recent Courses (latest 5) ──
        course_rows = await conn.fetch(
            """
            SELECT
                c.course_id, c.title, c.description,
                cc.slug AS category_slug, cc.display_name AS category_name,
                c.duration_minutes, c.language, c.status,
                c.created_at, c.expires_at,
                cp.progress_percentage, cp.completed
            FROM courses c
            LEFT JOIN course_categories cc ON cc.category_id = c.category_id
            LEFT JOIN course_progress cp ON cp.course_id = c.course_id AND cp.user_id = $1
            WHERE c.user_id = $1
            ORDER BY c.created_at DESC
            LIMIT 5
            """,
            user_id,
        )

        recent_courses = [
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
            )
            for r in course_rows
        ]

    dashboard = DashboardResponse(
        profile=profile,
        subscription=subscription,
        credit_wallet=credit_wallet,
        usage=usage,
        stats=stats,
        recent_courses=recent_courses,
    )

    return APIResponse(data=dashboard.model_dump(mode="json"))
