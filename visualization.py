"""folium 기반 지도 시각화."""

from __future__ import annotations

import time

import folium
import requests

from geocoding import GeocodedLocation
from input_handler import format_vehicle_display
from optimizer import OptimizedRoute
from routing import OSRM_BASE_URL

DEFAULT_TIMEOUT_SECONDS = 15
MAX_RETRIES = 2
RETRY_DELAY_SECONDS = 1.0
MAP_HEIGHT = 600


class VisualizationError(Exception):
    """지도 시각화 실패."""

    def __init__(self, message: str):
        self.message = message
        super().__init__(message)


def _format_coordinates(locations: list[GeocodedLocation]) -> str:
    return ";".join(f"{location.longitude},{location.latitude}" for location in locations)


def _fetch_route_geometry(
    locations: list[GeocodedLocation],
    *,
    base_url: str = OSRM_BASE_URL,
    max_retries: int = MAX_RETRIES,
    retry_delay_seconds: float = RETRY_DELAY_SECONDS,
) -> list[tuple[float, float]]:
    """OSRM Route API로 실제 도로 경로 좌표를 조회한다."""
    if len(locations) < 2:
        return []

    coordinates = _format_coordinates(locations)
    url = f"{base_url}/route/v1/driving/{coordinates}"
    last_error: Exception | None = None

    for attempt in range(max_retries + 1):
        try:
            response = requests.get(
                url,
                params={"overview": "full", "geometries": "geojson"},
                timeout=DEFAULT_TIMEOUT_SECONDS,
            )
            response.raise_for_status()
            payload = response.json()

            if payload.get("code") != "Ok" or not payload.get("routes"):
                message = payload.get("message", "경로 geometry 조회 실패")
                raise VisualizationError(f"OSRM 경로 조회 오류: {message}")

            geometry = payload["routes"][0]["geometry"]["coordinates"]
            return [(latitude, longitude) for longitude, latitude in geometry]
        except (VisualizationError, requests.RequestException) as exc:
            last_error = exc
            if attempt < max_retries:
                time.sleep(retry_delay_seconds)
                continue
            break

    if isinstance(last_error, VisualizationError):
        raise last_error
    if isinstance(last_error, requests.RequestException):
        raise VisualizationError(f"OSRM 서버 연결 실패: {last_error}") from last_error

    raise VisualizationError("도로 경로선을 가져오지 못했습니다.")


def _create_numbered_icon(visit_order: int, is_departure: bool) -> folium.DivIcon:
    background = "#2e7d32" if is_departure else "#1565c0"
    html = f"""
    <div style="
        background-color: {background};
        color: white;
        border: 2px solid white;
        border-radius: 50%;
        width: 28px;
        height: 28px;
        display: flex;
        align-items: center;
        justify-content: center;
        font-size: 14px;
        font-weight: bold;
        box-shadow: 0 1px 4px rgba(0,0,0,0.35);
    ">{visit_order}</div>
    """
    return folium.DivIcon(html=html, icon_size=(28, 28), icon_anchor=(14, 14))


def create_route_map(optimized_route: OptimizedRoute) -> folium.Map:
    """최적 경로를 folium 지도 객체로 생성한다."""
    locations = optimized_route.ordered_locations
    if not locations:
        raise VisualizationError("지도에 표시할 지점이 없습니다.")

    center_lat = sum(location.latitude for location in locations) / len(locations)
    center_lon = sum(location.longitude for location in locations) / len(locations)

    route_map = folium.Map(
        location=[center_lat, center_lon],
        zoom_start=12,
        tiles="OpenStreetMap",
    )

    for visit_order, location in enumerate(locations, start=1):
        role = "출발지" if location.is_departure else "경유지"
        customer = location.customer_name or "-"
        vehicle_info = format_vehicle_display(location)
        delivery_type = location.delivery_type or "-"
        popup_html = (
            f"<b>{visit_order}. {role}</b><br>"
            f"사이트: {customer}<br>"
            f"지역: {location.address}<br>"
            f"배송구분: {delivery_type}<br>"
            f"배차계획(차량): {vehicle_info}"
        )
        tooltip = f"{visit_order}. {vehicle_info} | {location.address}"
        folium.Marker(
            location=[location.latitude, location.longitude],
            popup=folium.Popup(popup_html, max_width=320),
            tooltip=tooltip,
            icon=_create_numbered_icon(visit_order, location.is_departure),
        ).add_to(route_map)

    if len(locations) >= 2:
        route_geometry = _fetch_route_geometry(locations)
        if route_geometry:
            folium.PolyLine(
                locations=route_geometry,
                color="#d32f2f",
                weight=5,
                opacity=0.85,
                tooltip="최적 방문 경로",
            ).add_to(route_map)

        bounds = [
            [location.latitude, location.longitude] for location in locations
        ]
        route_map.fit_bounds(bounds, padding=(40, 40))

    return route_map


def render_route_map(route_map: folium.Map, *, height: int = MAP_HEIGHT) -> None:
    """Streamlit(로컬·Cloud)에서 folium 지도를 표시한다."""
    from streamlit_folium import st_folium

    st_folium(
        route_map,
        height=height,
        use_container_width=True,
        returned_objects=[],
    )
