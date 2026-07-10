"""순열 기반 경유지 최적 순서 계산."""

from __future__ import annotations

from dataclasses import dataclass
from itertools import permutations

from geocoding import GeocodedLocation
from input_handler import format_vehicle_display
from routing import RouteMatrix

DISTANCE_WEIGHT = 0.7
TIME_WEIGHT = 0.3


@dataclass
class RouteSegment:
    """경로 내 단일 구간 정보."""

    from_location: GeocodedLocation
    to_location: GeocodedLocation
    distance_km: float
    duration_min: float


@dataclass
class OptimizedRoute:
    """최적화된 방문 순서 결과."""

    ordered_locations: list[GeocodedLocation]
    segments: list[RouteSegment]
    total_distance_km: float
    total_duration_min: float
    score: float
    evaluated_permutation_count: int


class OptimizationError(Exception):
    """최적 순서 계산 실패."""

    def __init__(self, message: str):
        self.message = message
        super().__init__(message)


def _normalize_values(values: list[float]) -> list[float]:
    if not values:
        return []

    min_value = min(values)
    max_value = max(values)
    if max_value == min_value:
        return [0.0 for _ in values]

    return [(value - min_value) / (max_value - min_value) for value in values]


def _build_route_segments(
    route_matrix: RouteMatrix,
    route_indices: list[int],
) -> tuple[list[RouteSegment], float, float]:
    segments: list[RouteSegment] = []
    total_distance = 0.0
    total_duration = 0.0

    for start_index, end_index in zip(route_indices, route_indices[1:]):
        from_location = route_matrix.locations[start_index]
        to_location = route_matrix.locations[end_index]
        distance_km = route_matrix.distance_km(start_index, end_index)
        duration_min = route_matrix.duration_min(start_index, end_index)

        segments.append(
            RouteSegment(
                from_location=from_location,
                to_location=to_location,
                distance_km=distance_km,
                duration_min=duration_min,
            )
        )
        total_distance += distance_km
        total_duration += duration_min

    return segments, total_distance, total_duration


def optimize_route(route_matrix: RouteMatrix) -> OptimizedRoute:
    """출발지를 고정한 채 경유지 순열을 비교해 최적 경로를 계산한다."""
    location_count = route_matrix.location_count()
    if location_count == 0:
        raise OptimizationError("최적화할 지점이 없습니다.")

    if location_count == 1:
        only_location = route_matrix.locations[0]
        return OptimizedRoute(
            ordered_locations=[only_location],
            segments=[],
            total_distance_km=0.0,
            total_duration_min=0.0,
            score=0.0,
            evaluated_permutation_count=1,
        )

    waypoint_indices = list(range(1, location_count))
    candidate_routes: list[dict] = []

    if not waypoint_indices:
        route_indices = [0]
    else:
        for permutation in permutations(waypoint_indices):
            route_indices = [0, *permutation]
            segments, total_distance, total_duration = _build_route_segments(
                route_matrix,
                route_indices,
            )
            candidate_routes.append(
                {
                    "route_indices": route_indices,
                    "segments": segments,
                    "total_distance": total_distance,
                    "total_duration": total_duration,
                }
            )

    if not candidate_routes:
        route_indices = [0]
        segments, total_distance, total_duration = _build_route_segments(
            route_matrix,
            route_indices,
        )
        candidate_routes.append(
            {
                "route_indices": route_indices,
                "segments": segments,
                "total_distance": total_distance,
                "total_duration": total_duration,
            }
        )

    distances = [item["total_distance"] for item in candidate_routes]
    durations = [item["total_duration"] for item in candidate_routes]
    normalized_distances = _normalize_values(distances)
    normalized_durations = _normalize_values(durations)

    best_candidate = None
    best_score = float("inf")

    for index, candidate in enumerate(candidate_routes):
        score = (
            normalized_distances[index] * DISTANCE_WEIGHT
            + normalized_durations[index] * TIME_WEIGHT
        )
        if score < best_score:
            best_score = score
            best_candidate = candidate

    if best_candidate is None:
        raise OptimizationError("최적 경로를 찾지 못했습니다.")

    ordered_locations = [
        route_matrix.locations[index] for index in best_candidate["route_indices"]
    ]

    return OptimizedRoute(
        ordered_locations=ordered_locations,
        segments=best_candidate["segments"],
        total_distance_km=round(best_candidate["total_distance"], 3),
        total_duration_min=round(best_candidate["total_duration"], 2),
        score=round(best_score, 4),
        evaluated_permutation_count=len(candidate_routes),
    )


def optimized_route_to_rows(optimized_route: OptimizedRoute) -> list[dict]:
    """최적 경로 결과를 표 형태로 변환한다."""
    rows: list[dict] = []

    for visit_order, location in enumerate(optimized_route.ordered_locations, start=1):
        segment_distance = 0.0
        segment_duration = 0.0

        if visit_order > 1:
            segment = optimized_route.segments[visit_order - 2]
            segment_distance = segment.distance_km
            segment_duration = segment.duration_min

        rows.append(
            {
                "방문순서": visit_order,
                "구분": "출발지" if location.is_departure else "경유지",
                "배송구분": location.delivery_type or "-",
                "사이트": location.customer_name or "-",
                "지역(주소)": location.address,
                "배차계획(차량)": format_vehicle_display(location),
                "구간거리(km)": segment_distance if visit_order > 1 else 0.0,
                "구간시간(분)": segment_duration if visit_order > 1 else 0.0,
            }
        )

    return rows
