"""샘플 입력 데이터."""

from __future__ import annotations

from io import BytesIO

import pandas as pd

from input_handler import RouteInput, build_route_input_from_text

SAMPLE_DEPARTURE = "서울특별시 중구 세종대로 110"
SAMPLE_WAYPOINTS = [
    "서울특별시 종로구 세종로 1-68",
    "서울특별시 용산구 한강대로 405",
    "서울특별시 마포구 월드컵북로 400",
]


def get_sample_route_input() -> RouteInput:
    """데모용 샘플 RouteInput을 반환한다."""
    return build_route_input_from_text(
        departure_address=SAMPLE_DEPARTURE,
        waypoint_addresses=SAMPLE_WAYPOINTS,
        waypoint_customer_names=["종로 거래처", "용산 거래처", "마포 거래처"],
    )


def create_sample_excel_bytes() -> bytes:
    """샘플 엑셀 입력 파일 바이너리를 생성한다."""
    dataframe = pd.DataFrame(
        [
            {"순번": 1, "주소": SAMPLE_DEPARTURE, "거래처명(선택)": "본사"},
            {"순번": 2, "주소": SAMPLE_WAYPOINTS[0], "거래처명(선택)": "종로 거래처"},
            {"순번": 3, "주소": SAMPLE_WAYPOINTS[1], "거래처명(선택)": "용산 거래처"},
            {"순번": 4, "주소": SAMPLE_WAYPOINTS[2], "거래처명(선택)": "마포 거래처"},
        ]
    )
    buffer = BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        dataframe.to_excel(writer, index=False, sheet_name="입력샘플")
    return buffer.getvalue()
