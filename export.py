"""결과 엑셀 저장."""

from __future__ import annotations

from datetime import datetime
from io import BytesIO

import pandas as pd

from input_handler import format_vehicle_display
from optimizer import OptimizedRoute

EXPORT_COLUMNS = (
    "순번",
    "배송구분",
    "사이트",
    "지역(주소)",
    "배차계획(차량)",
    "구간거리(km)",
    "구간시간(분)",
)


def optimized_route_to_export_dataframe(optimized_route: OptimizedRoute) -> pd.DataFrame:
    """최적 경로 결과를 엑셀 저장용 DataFrame으로 변환한다."""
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
                "순번": visit_order,
                "배송구분": location.delivery_type or "",
                "사이트": location.customer_name,
                "지역(주소)": location.address,
                "배차계획(차량)": format_vehicle_display(location),
                "구간거리(km)": segment_distance,
                "구간시간(분)": segment_duration,
            }
        )

    return pd.DataFrame(rows, columns=list(EXPORT_COLUMNS))


def build_excel_filename(prefix: str = "배송경로최적화") -> str:
    """다운로드 파일명을 생성한다."""
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    return f"{prefix}_{timestamp}.xlsx"


def create_result_excel(optimized_route: OptimizedRoute) -> tuple[bytes, str]:
    """최적 경로 결과를 엑셀 바이너리로 생성한다."""
    dataframe = optimized_route_to_export_dataframe(optimized_route)
    buffer = BytesIO()

    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        dataframe.to_excel(writer, index=False, sheet_name="최적경로")

    return buffer.getvalue(), build_excel_filename()
