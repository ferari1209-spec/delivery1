"""Nominatim 기반 지오코딩."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable

from geopy.exc import GeocoderServiceError, GeocoderTimedOut
from geopy.geocoders import Nominatim

from input_handler import Location, RouteInput, format_vehicle_display

DEFAULT_USER_AGENT = "delivery-route-optimizer-poc/1.0"
DEFAULT_DELAY_SECONDS = 1.0
DEFAULT_TIMEOUT_SECONDS = 10


@dataclass
class GeocodedLocation:
    """좌표가 확보된 방문지."""

    order: int
    address: str
    customer_name: str
    is_departure: bool
    latitude: float
    longitude: float
    delivery_type: str = ""
    vehicle_plan: str = ""

    @classmethod
    def from_location(cls, location: Location, latitude: float, longitude: float) -> GeocodedLocation:
        return cls(
            order=location.order,
            address=location.address,
            customer_name=location.customer_name,
            is_departure=location.is_departure,
            latitude=latitude,
            longitude=longitude,
            delivery_type=location.delivery_type,
            vehicle_plan=location.vehicle_plan,
        )


@dataclass
class GeocodingFailure:
    """지오코딩 실패 정보."""

    location: Location
    reason: str


@dataclass
class GeocodingResult:
    """지오코딩 전체 결과."""

    succeeded: list[GeocodedLocation]
    failed: list[GeocodingFailure]

    @property
    def is_complete(self) -> bool:
        return len(self.failed) == 0 and len(self.succeeded) > 0

    def all_geocoded(self) -> list[GeocodedLocation]:
        return sorted(self.succeeded, key=lambda item: item.order)


class GeocodingError(Exception):
    """지오코딩 처리 중 치명적 오류."""

    def __init__(self, message: str):
        self.message = message
        super().__init__(message)


ProgressCallback = Callable[[int, int, Location], None]


def _create_geolocator(user_agent: str) -> Nominatim:
    return Nominatim(user_agent=user_agent, timeout=DEFAULT_TIMEOUT_SECONDS)


def geocode_address(
    geolocator: Nominatim,
    address: str,
) -> tuple[float, float] | None:
    """단일 주소를 좌표로 변환한다."""
    try:
        result = geolocator.geocode(
            query=address,
            country_codes="kr",
            addressdetails=False,
        )
    except (GeocoderTimedOut, GeocoderServiceError) as exc:
        raise GeocodingError(f"지오코딩 서비스 오류: {exc}") from exc

    if result is None:
        return None

    return result.latitude, result.longitude


def geocode_locations(
    locations: list[Location],
    *,
    delay_seconds: float = DEFAULT_DELAY_SECONDS,
    user_agent: str = DEFAULT_USER_AGENT,
    on_progress: ProgressCallback | None = None,
) -> GeocodingResult:
    """여러 주소를 순차적으로 지오코딩한다."""
    if not locations:
        raise GeocodingError("지오코딩할 주소가 없습니다.")

    geolocator = _create_geolocator(user_agent)
    succeeded: list[GeocodedLocation] = []
    failed: list[GeocodingFailure] = []
    total = len(locations)

    for index, location in enumerate(locations):
        if on_progress is not None:
            on_progress(index + 1, total, location)

        if index > 0 and delay_seconds > 0:
            time.sleep(delay_seconds)

        try:
            coordinates = geocode_address(geolocator, location.address)
        except GeocodingError as exc:
            failed.append(GeocodingFailure(location=location, reason=exc.message))
            continue

        if coordinates is None:
            label = "출발지" if location.is_departure else f"경유지(순번 {location.order})"
            failed.append(
                GeocodingFailure(
                    location=location,
                    reason=f"{label} 주소를 찾을 수 없습니다. 도로명 주소로 다시 입력해 주세요.",
                )
            )
            continue

        latitude, longitude = coordinates
        succeeded.append(GeocodedLocation.from_location(location, latitude, longitude))

    return GeocodingResult(succeeded=succeeded, failed=failed)


def geocode_route_input(
    route_input: RouteInput,
    *,
    delay_seconds: float = DEFAULT_DELAY_SECONDS,
    user_agent: str = DEFAULT_USER_AGENT,
    on_progress: ProgressCallback | None = None,
) -> GeocodingResult:
    """RouteInput의 모든 방문지를 지오코딩한다."""
    return geocode_locations(
        route_input.all_locations(),
        delay_seconds=delay_seconds,
        user_agent=user_agent,
        on_progress=on_progress,
    )


def geocoded_locations_to_rows(geocoded_locations: list[GeocodedLocation]) -> list[dict]:
    """미리보기용 행 목록 생성."""
    rows = []
    for item in sorted(geocoded_locations, key=lambda location: location.order):
        rows.append(
            {
                "순번": item.order,
                "구분": "출발지" if item.is_departure else "경유지",
                "배송구분": item.delivery_type or "-",
                "사이트": item.customer_name or "-",
                "지역(주소)": item.address,
                "배차계획(차량)": format_vehicle_display(item),
                "위도": round(item.latitude, 6),
                "경도": round(item.longitude, 6),
            }
        )
    return rows
