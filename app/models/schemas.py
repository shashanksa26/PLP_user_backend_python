"""
Pydantic V2 response models for all API endpoints.
"""

from datetime import datetime
from typing import Any, Generic, List, Optional, TypeVar
from uuid import UUID

from pydantic import BaseModel, Field

T = TypeVar("T")


# ── Generic Pagination Wrapper ──────────────────────────────────────────────

class PaginatedResponse(BaseModel, Generic[T]):
    """Paginated list response."""
    items: List[T]
    total: int
    page: int
    limit: int
    has_next: bool


# ── User / Profile ──────────────────────────────────────────────────────────

class UserProfile(BaseModel):
    user_id: UUID
    email: str
    full_name: str
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    bio: Optional[str] = None
    profile_url: Optional[str] = None
    country: Optional[str] = None
    date_of_birth: Optional[str] = None
    auth_method: str
    email_verified: bool
    created_at: datetime


# ── Subscription ────────────────────────────────────────────────────────────

class SubscriptionInfo(BaseModel):
    subscription_id: UUID
    plan_name: str
    display_name: str
    plan_type: Optional[str] = None
    status: str
    current_period_start: Optional[datetime] = None
    current_period_end: Optional[datetime] = None
    cancel_at_period_end: bool = False
    # Plan features
    courses_per_month_limit: Optional[int] = None
    max_course_duration_minutes: int = 10
    save_content_enabled: bool = False
    voice_change_enabled: bool = False
    pdf_export_enabled: bool = False


# ── Credit Wallet ───────────────────────────────────────────────────────────

class CreditWalletInfo(BaseModel):
    wallet_id: UUID
    current_balance: float
    lifetime_earned: float
    lifetime_spent: float


# ── Courses ─────────────────────────────────────────────────────────────────

class CourseListItem(BaseModel):
    course_id: UUID
    title: str
    description: Optional[str] = None
    category_slug: Optional[str] = None
    category_name: Optional[str] = None
    duration_minutes: Optional[int] = None
    language: str = "en"
    status: str
    progress_percentage: Optional[float] = None
    completed: Optional[bool] = None
    created_at: datetime
    expires_at: Optional[datetime] = None
    is_saved: Optional[bool] = False


class CourseContentSection(BaseModel):
    content_id: UUID
    section_type: str
    section_order: int
    text_content: Optional[str] = None
    thumbnail_url: Optional[str] = None
    video_url: Optional[str] = None
    audio_url: Optional[str] = None
    duration_seconds: Optional[int] = None


class QuizInfo(BaseModel):
    quiz_id: UUID
    title: str
    passing_score: int
    time_limit_minutes: Optional[int] = None
    total_questions: int = 0


class CertificateInfo(BaseModel):
    certificate_id: UUID
    certificate_number: str
    certificate_url: Optional[str] = None
    issued_at: datetime


class CourseProgressInfo(BaseModel):
    current_section: int = 0
    progress_percentage: float = 0.0
    completed: bool = False
    last_accessed_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None


class CourseDetail(BaseModel):
    course_id: UUID
    title: str
    description: Optional[str] = None
    search_query: Optional[str] = None
    category_slug: Optional[str] = None
    category_name: Optional[str] = None
    duration_minutes: Optional[int] = None
    language: str = "en"
    status: str
    created_at: datetime
    expires_at: Optional[datetime] = None
    content: List[CourseContentSection] = []
    progress: Optional[CourseProgressInfo] = None
    quizzes: List[QuizInfo] = []
    certificate: Optional[CertificateInfo] = None
    is_saved: bool = False


# ── Library ─────────────────────────────────────────────────────────────────

class LibraryCourse(BaseModel):
    course_id: UUID
    title: str
    description: Optional[str] = None
    category_slug: Optional[str] = None
    category_name: Optional[str] = None
    duration_minutes: Optional[int] = None
    language: str = "en"
    creator_name: str
    created_at: datetime
    is_saved: bool = False


class SavedCourseItem(BaseModel):
    saved_id: UUID
    course_id: UUID
    title: str
    description: Optional[str] = None
    category_slug: Optional[str] = None
    category_name: Optional[str] = None
    duration_minutes: Optional[int] = None
    language: str = "en"
    status: str
    creator_name: str
    saved_at: datetime


# ── Dashboard ───────────────────────────────────────────────────────────────

class DashboardStats(BaseModel):
    total_courses: int = 0
    completed_courses: int = 0
    in_progress_courses: int = 0
    certificates_earned: int = 0
    saved_courses: int = 0


class SubscriptionUsageInfo(BaseModel):
    courses_generated: int = 0
    total_minutes_used: int = 0
    month: Optional[str] = None


class DashboardResponse(BaseModel):
    profile: UserProfile
    subscription: Optional[SubscriptionInfo] = None
    credit_wallet: Optional[CreditWalletInfo] = None
    usage: Optional[SubscriptionUsageInfo] = None
    stats: DashboardStats
    recent_courses: List[CourseListItem] = []


# ── Generic API Response ────────────────────────────────────────────────────

class APIResponse(BaseModel):
    success: bool = True
    message: str = "OK"
    data: Optional[Any] = None
