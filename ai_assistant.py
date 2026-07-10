"""Google Gemini API 보조 기능."""

from __future__ import annotations

import re
import time
from datetime import datetime, timedelta, timezone

from input_handler import RouteInput
from optimizer import OptimizedRoute
from secrets_config import (
    get_gemini_api_key,
    get_gemini_api_key_or_raise,
    get_gemini_model_candidates,
)

KST = timezone(timedelta(hours=9))
DAILY_QUOTA_HEADER = (
    "Gemini API **일일 무료 사용 한도**를 모두 사용했습니다. "
    "**다음 날(한국 시간 0시 이후)**까지 기다린 뒤 다시 시도해 주세요.\n\n"
    "아래는 API 없이 경로 데이터를 바탕으로 생성한 **기본 코멘트**입니다.\n\n"
)


class AIAssistantError(Exception):
    """AI 보조 기능 처리 실패."""

    def __init__(self, message: str):
        self.message = message
        super().__init__(message)


class DailyQuotaExceededError(AIAssistantError):
    """Gemini API 일일 사용 한도 초과."""


def is_ai_configured() -> bool:
    """Gemini API 키가 설정되어 있는지 확인한다."""
    return bool(get_gemini_api_key())


def _get_api_key() -> str:
    try:
        return get_gemini_api_key_or_raise()
    except ValueError as exc:
        raise AIAssistantError(str(exc)) from exc


def _is_quota_error(exc: Exception) -> bool:
    text = str(exc).lower()
    return any(
        keyword in text
        for keyword in ("429", "quota", "resource exhausted", "rate limit", "rate-limit")
    )


def _is_daily_quota_error(exc: Exception) -> bool:
    text = str(exc).lower().replace("_", "").replace("-", "")
    return any(
        keyword in text
        for keyword in (
            "generateRequestsPerDay",
            "perdaypermodel",
            "perdayperproject",
            "freetierrequests",
        )
    ) or ("limit: 0" in str(exc).lower() and "free_tier" in str(exc).lower())


def _extract_retry_seconds(exc: Exception) -> float | None:
    match = re.search(r"retry in ([0-9]+(?:\.[0-9]+)?)s", str(exc), re.IGNORECASE)
    if not match:
        return None
    return float(match.group(1))


def _next_kst_midnight_label() -> str:
    now = datetime.now(KST)
    next_midnight = (now + timedelta(days=1)).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    return next_midnight.strftime("%Y-%m-%d %H:%M")


def _format_daily_quota_error() -> str:
    return (
        "Gemini API 일일 무료 사용 한도를 모두 사용했습니다.\n\n"
        f"다음 이용 가능 시각(한국 시간): **{_next_kst_midnight_label()}** 이후\n\n"
        "지금은 AI 생성 대신 아래 **기본 코멘트**를 표시합니다. "
        "지오코딩·최적화·지도·엑셀 저장은 계속 사용할 수 있습니다."
    )


def _format_minute_quota_error(exc: Exception) -> str:
    retry_seconds = _extract_retry_seconds(exc)
    retry_hint = ""
    if retry_seconds is not None:
        retry_hint = f" 약 {int(retry_seconds) + 1}초 후 다시 시도해 보세요."

    return (
        "Gemini API 호출 한도에 일시적으로 도달했습니다."
        f"{retry_hint}\n\n"
        "잠시 후 다시 시도하거나, Streamlit Secrets 또는 `.streamlit/secrets.toml`에 "
        "`GEMINI_MODEL = \"gemini-2.0-flash-lite\"`를 설정해 보세요."
    )


def _generate_with_model(model_name: str, prompt: str):
    import google.generativeai as genai

    genai.configure(api_key=_get_api_key())
    model = genai.GenerativeModel(model_name)
    return model.generate_content(prompt)


def _call_gemini(prompt: str) -> str:
    try:
        import google.generativeai as genai  # noqa: F401
    except ImportError as exc:
        raise AIAssistantError(
            "google-generativeai 패키지가 설치되지 않았습니다. "
            "`pip install google-generativeai` 후 다시 시도해 주세요."
        ) from exc

    model_candidates = get_gemini_model_candidates()
    last_minute_quota_error: Exception | None = None

    for model_name in model_candidates:
        for attempt in range(2):
            try:
                response = _generate_with_model(model_name, prompt)
                text = getattr(response, "text", None)
                if not text or not text.strip():
                    raise AIAssistantError("Gemini API가 빈 응답을 반환했습니다.")
                return text.strip()
            except AIAssistantError:
                raise
            except Exception as exc:
                if _is_daily_quota_error(exc):
                    raise DailyQuotaExceededError(_format_daily_quota_error()) from exc

                if not _is_quota_error(exc):
                    raise AIAssistantError(f"Gemini API 호출 실패: {exc}") from exc

                last_minute_quota_error = exc
                retry_seconds = _extract_retry_seconds(exc)
                if attempt == 0 and retry_seconds is not None and retry_seconds <= 60:
                    time.sleep(retry_seconds + 1)
                    continue
                break

    if last_minute_quota_error is not None:
        raise AIAssistantError(_format_minute_quota_error(last_minute_quota_error))

    raise AIAssistantError("Gemini API 호출에 실패했습니다.")


def _format_route_input(route_input: RouteInput) -> str:
    lines: list[str] = []
    for location in route_input.all_locations():
        role = "출발지" if location.is_departure else f"경유지(순번 {location.order})"
        customer = f", 거래처명: {location.customer_name}" if location.customer_name else ""
        lines.append(f"- {role}{customer}: {location.address}")
    return "\n".join(lines)


def _format_optimized_route(optimized_route: OptimizedRoute) -> str:
    lines = [
        f"총 이동거리: {optimized_route.total_distance_km} km",
        f"총 이동시간: {optimized_route.total_duration_min} 분",
        "방문 순서:",
    ]

    for visit_order, location in enumerate(optimized_route.ordered_locations, start=1):
        role = "출발지" if location.is_departure else "경유지"
        customer = f" ({location.customer_name})" if location.customer_name else ""
        lines.append(f"{visit_order}. [{role}]{customer} {location.address}")

    if optimized_route.segments:
        lines.append("구간별 정보:")
        for index, segment in enumerate(optimized_route.segments, start=1):
            lines.append(
                f"- 구간 {index}: {segment.from_location.address} -> {segment.to_location.address} | "
                f"{segment.distance_km} km, {segment.duration_min} 분"
            )

    return "\n".join(lines)


def _generate_local_route_summary(optimized_route: OptimizedRoute) -> str:
    visit_order = " → ".join(
        location.address for location in optimized_route.ordered_locations
    )
    return (
        f"{visit_order} 순서로 방문 시 "
        f"총 {optimized_route.total_distance_km} km, "
        f"{optimized_route.total_duration_min} 분이 소요됩니다."
    )


def _generate_local_route_review_comments(optimized_route: OptimizedRoute) -> str:
    comments: list[str] = []

    if not optimized_route.segments:
        comments.append("- 경유지가 없어 추가로 검토할 이동 구간이 없습니다.")
    else:
        distances = [segment.distance_km for segment in optimized_route.segments]
        durations = [segment.duration_min for segment in optimized_route.segments]
        avg_distance = sum(distances) / len(distances)
        avg_duration = sum(durations) / len(durations)

        for index, segment in enumerate(optimized_route.segments, start=1):
            if segment.distance_km >= avg_distance * 1.5:
                comments.append(
                    f"- 구간 {index} ({segment.from_location.address} → {segment.to_location.address})의 "
                    f"거리 {segment.distance_km} km가 다른 구간보다 깁니다."
                )
            if segment.duration_min >= avg_duration * 1.5:
                comments.append(
                    f"- 구간 {index}의 이동시간 {segment.duration_min} 분이 상대적으로 깁니다."
                )

        if not comments:
            comments.append("- 구간별 거리·시간이 비교적 고르게 분포된 경로입니다.")

    comments.append(
        f"- 총 이동거리 {optimized_route.total_distance_km} km, "
        f"총 이동시간 {optimized_route.total_duration_min} 분입니다."
    )
    comments.append(
        f"- 방문 순서: {' → '.join(location.address for location in optimized_route.ordered_locations)}"
    )
    return "\n".join(comments)


def _generate_local_address_suggestions(route_input: RouteInput) -> str:
    lines = [
        "- 건물명만 있는 주소는 도로명 주소(시/구/도로명/번호)로 보완하면 지오코딩 성공률이 높아집니다.",
    ]
    for location in route_input.all_locations():
        role = "출발지" if location.is_departure else f"경유지 {location.order - 1}"
        lines.append(f"- [{role}] {location.address} → 시·구·도로명·번지 포함 여부 확인")
    return "\n".join(lines)


def _with_daily_quota_fallback(local_content: str) -> str:
    return f"{DAILY_QUOTA_HEADER}{local_content}"


def suggest_address_refinements(route_input: RouteInput) -> str:
    """비정형 주소를 지오코딩 가능한 형태로 보정 제안한다."""
    prompt = f"""당신은 한국 배송 주소 정제 도우미입니다.
아래 주소 목록을 OpenStreetMap Nominatim 지오코딩에 적합한 형태로 보정하는 제안을 작성하세요.

작성 규칙:
- 각 주소마다 한 줄씩 "원본 -> 제안" 형식 사용
- 건물명·약칭만 있는 경우 가능한 도로명 주소 형태로 보정
- 확실하지 않은 경우 추가로 필요한 정보를 명시
- 불필요한 서론 없이 결과만 한국어로 작성

주소 목록:
{_format_route_input(route_input)}
"""
    try:
        return _call_gemini(prompt)
    except DailyQuotaExceededError:
        return _with_daily_quota_fallback(_generate_local_address_suggestions(route_input))


def summarize_optimized_route(optimized_route: OptimizedRoute) -> str:
    """최적 경로 결과를 자연어로 요약한다."""
    prompt = f"""당신은 배송 경로 안내 도우미입니다.
아래 최적 배송 경로 결과를 실무 담당자가 바로 이해할 수 있도록 2~3문장으로 요약하세요.

작성 규칙:
- 방문 순서, 총 거리, 총 시간을 반드시 포함
- 예시: "A -> C -> B 순서로 방문 시 총 32km, 58분이 소요됩니다."
- 한국어로 간결하게 작성

결과 데이터:
{_format_optimized_route(optimized_route)}
"""
    try:
        return _call_gemini(prompt)
    except DailyQuotaExceededError:
        return _with_daily_quota_fallback(_generate_local_route_summary(optimized_route))


def generate_route_review_comments(optimized_route: OptimizedRoute) -> str:
    """경로 결과에서 주의할 구간이나 이상치를 코멘트한다."""
    prompt = f"""당신은 배송 경로 검토 도우미입니다.
아래 최적 경로의 구간별 거리·시간을 검토하고 실무자가 확인해야 할 코멘트를 작성하세요.

작성 규칙:
- 다른 구간 대비 유난히 먼 거리/긴 시간 구간이 있으면 짚어줄 것
- 특이사항이 없으면 "전체적으로 균형 잡힌 경로"라고 명시
- 3~5개 bullet point 이내, 한국어로 작성

결과 데이터:
{_format_optimized_route(optimized_route)}
"""
    try:
        return _call_gemini(prompt)
    except DailyQuotaExceededError:
        return _with_daily_quota_fallback(
            _generate_local_route_review_comments(optimized_route)
        )
