"""전체 처리 파이프라인 (입력 → 지오코딩 → 라우팅 → 최적화 → 지도)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

import folium

from geocoding import GeocodingResult, GeocodingError, geocode_route_input
from input_handler import RouteInput
from optimizer import OptimizationError, OptimizedRoute, optimize_route
from routing import RouteMatrix, RoutingError, build_route_matrix
from visualization import VisualizationError, create_route_map

GeocodingProgressCallback = Callable[[int, int, object], None]


class PipelineError(Exception):
    """파이프라인 실행 실패."""

    def __init__(self, stage: str, message: str):
        self.stage = stage
        self.message = message
        super().__init__(message)


@dataclass
class PipelineResult:
    """파이프라인 실행 결과."""

    geocoding_result: GeocodingResult
    route_matrix: RouteMatrix | None
    optimized_route: OptimizedRoute | None
    route_map: folium.Map | None


def execute_pipeline(
    route_input: RouteInput,
    *,
    include_map: bool = True,
    geocoding_progress: GeocodingProgressCallback | None = None,
) -> PipelineResult:
    """주소 입력부터 최적 경로·지도 생성까지 일괄 실행한다."""
    try:
        geocoding_result = geocode_route_input(
            route_input,
            on_progress=geocoding_progress,
        )
    except GeocodingError as exc:
        raise PipelineError("지오코딩", exc.message) from exc

    if not geocoding_result.is_complete:
        failed_addresses = ", ".join(
            failure.location.address for failure in geocoding_result.failed
        )
        raise PipelineError(
            "지오코딩",
            f"다음 주소를 변환하지 못했습니다: {failed_addresses}",
        )

    geocoded_locations = geocoding_result.all_geocoded()
    route_matrix: RouteMatrix | None = None
    optimized_route: OptimizedRoute | None = None
    route_map: folium.Map | None = None

    if len(geocoded_locations) < 2:
        return PipelineResult(
            geocoding_result=geocoding_result,
            route_matrix=None,
            optimized_route=None,
            route_map=None,
        )

    try:
        route_matrix = build_route_matrix(geocoded_locations)
    except RoutingError as exc:
        raise PipelineError("거리·시간 조회", exc.message) from exc

    try:
        optimized_route = optimize_route(route_matrix)
    except OptimizationError as exc:
        raise PipelineError("최적 순서 계산", exc.message) from exc

    if include_map:
        try:
            route_map = create_route_map(optimized_route)
        except VisualizationError as exc:
            raise PipelineError("지도 시각화", exc.message) from exc

    return PipelineResult(
        geocoding_result=geocoding_result,
        route_matrix=route_matrix,
        optimized_route=optimized_route,
        route_map=route_map,
    )
