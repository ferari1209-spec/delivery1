"""OSRM 기반 거리·시간 매트릭스 조회."""

from __future__ import annotations

import time
from dataclasses import dataclass

import pandas as pd
import requests

from geocoding import GeocodedLocation

OSRM_BASE_URL = "https://router.project-osrm.org"
DEFAULT_TIMEOUT_SECONDS = 15
MAX_RETRIES = 2
RETRY_DELAY_SECONDS = 1.0


class RoutingError(Exception):
    """거리·시간 조회 실패."""

    def __init__(self, message: str):
        self.message = message
        super().__init__(message)


@dataclass
class RouteMatrix:
    """지점 간 거리·시간 매트릭스."""

    locations: list[GeocodedLocation]
    distances_km: list[list[float]]
    durations_min: list[list[float]]

    def distance_km(self, from_index: int, to_index: int) -> float:
        return self.distances_km[from_index][to_index]

    def duration_min(self, from_index: int, to_index: int) -> float:
        return self.durations_min[from_index][to_index]

    def location_count(self) -> int:
        return len(self.locations)


def _format_coordinates(locations: list[GeocodedLocation]) -> str:
    return ";".join(f"{location.longitude},{location.latitude}" for location in locations)


def _location_label(location: GeocodedLocation) -> str:
    role = "출발지" if location.is_departure else f"순번{location.order}"
    return f"{role}: {location.address}"


def _convert_matrix_values(
    raw_values: list[list[float | None]],
    *,
    is_distance: bool,
) -> list[list[float]]:
    converted: list[list[float]] = []

    for row_index, row in enumerate(raw_values):
        converted_row: list[float] = []
        for col_index, value in enumerate(row):
            if value is None:
                from_label = _location_label_index(row_index)
                to_label = _location_label_index(col_index)
                raise RoutingError(
                    f"{from_label} → {to_label} 구간의 "
                    f"{'거리' if is_distance else '시간'} 정보를 가져올 수 없습니다."
                )
            if is_distance:
                converted_row.append(round(value / 1000, 3))
            else:
                converted_row.append(round(value / 60, 2))
        converted.append(converted_row)

    return converted


def _location_label_index(index: int) -> str:
    return f"지점 {index + 1}"


def _fetch_osrm_table(
    coordinates: str,
    *,
    base_url: str = OSRM_BASE_URL,
    timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS,
) -> dict:
    url = f"{base_url}/table/v1/driving/{coordinates}"
    response = requests.get(
        url,
        params={"annotations": "distance,duration"},
        timeout=timeout_seconds,
    )
    response.raise_for_status()
    payload = response.json()

    if payload.get("code") != "Ok":
        message = payload.get("message", "알 수 없는 OSRM 오류")
        raise RoutingError(f"OSRM 응답 오류: {message}")

    return payload


def build_route_matrix(
    locations: list[GeocodedLocation],
    *,
    base_url: str = OSRM_BASE_URL,
    max_retries: int = MAX_RETRIES,
    retry_delay_seconds: float = RETRY_DELAY_SECONDS,
) -> RouteMatrix:
    """지오코딩된 지점들의 거리·시간 매트릭스를 조회한다."""
    if len(locations) < 2:
        raise RoutingError("거리·시간 조회에는 최소 2개 지점이 필요합니다.")

    sorted_locations = sorted(locations, key=lambda item: item.order)
    coordinates = _format_coordinates(sorted_locations)
    last_error: Exception | None = None

    for attempt in range(max_retries + 1):
        try:
            payload = _fetch_osrm_table(coordinates, base_url=base_url)
            distances_km = _convert_matrix_values(payload["distances"], is_distance=True)
            durations_min = _convert_matrix_values(payload["durations"], is_distance=False)
            return RouteMatrix(
                locations=sorted_locations,
                distances_km=distances_km,
                durations_min=durations_min,
            )
        except (RoutingError, requests.RequestException) as exc:
            last_error = exc
            if attempt < max_retries:
                time.sleep(retry_delay_seconds)
                continue
            break

    if isinstance(last_error, RoutingError):
        raise last_error

    if isinstance(last_error, requests.RequestException):
        raise RoutingError(f"OSRM 서버 연결 실패: {last_error}") from last_error

    raise RoutingError("거리·시간 조회에 실패했습니다.")


def distance_matrix_to_dataframe(route_matrix: RouteMatrix) -> pd.DataFrame:
    """거리(km) 매트릭스를 표 형태로 변환한다."""
    labels = [_location_label(location) for location in route_matrix.locations]
    return pd.DataFrame(
        route_matrix.distances_km,
        index=labels,
        columns=labels,
    )


def duration_matrix_to_dataframe(route_matrix: RouteMatrix) -> pd.DataFrame:
    """시간(분) 매트릭스를 표 형태로 변환한다."""
    labels = [_location_label(location) for location in route_matrix.locations]
    return pd.DataFrame(
        route_matrix.durations_min,
        index=labels,
        columns=labels,
    )
