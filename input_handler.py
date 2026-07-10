"""주소 입력 처리 (텍스트 입력, 엑셀 업로드)."""

from __future__ import annotations

from dataclasses import dataclass
from io import BytesIO
from typing import BinaryIO

import pandas as pd

MAX_WAYPOINTS = 5
MAX_LOCATIONS = 6  # 출발지 1 + 경유지 5

# 간단 PoC 입력 형식
REQUIRED_SIMPLE_COLUMNS = ("순번", "주소")
CUSTOMER_NAME_COLUMNS = ("거래처명(선택)", "거래처명", "사이트")

# 실무 배송자료 형식 (배송자료 확인.xlsx)
DELIVERY_HEADER_ROW = 1  # 1행=제목, 2행=헤더 (pandas header=1)
DELIVERY_SITE_COLUMN = "사이트"
DELIVERY_TYPE_COLUMN = "구분"
DELIVERY_ADDRESS_COLUMN = "지역"
DELIVERY_ADDRESS_PRIMARY_COLUMNS = ("주소1", "지역1")
DELIVERY_ADDRESS_PART2_COLUMN = "지역2"  # 경로 최적화에는 사용하지 않음
DELIVERY_VEHICLE_COLUMN = "배차계획"
DELIVERY_VEHICLE_PRIMARY_COLUMN = "배차계획1"
DELIVERY_VEHICLE_SECONDARY_COLUMN = "배차계획2"
DELIVERY_OPTIONAL_COLUMNS = (
    "전화번호",
    "받는사람",
    "품목",
    "수량",
    "요청자",
    "출발시간",
    "도착요청시간",
    "엘베",
    "비고",
)
DELIVERY_COLUMN_EXAMPLE = (
    "구분 | 사이트 | 주소1 | 주소2 | 전화번호 | 받는사람 | 품목 | 수량 | 요청자 | "
    "배차계획1 | 출발시간 | 도착요청시간 | 엘베 | 비고 | 배차계획2"
)


@dataclass
class Location:
    """단일 방문지 정보."""

    order: int
    address: str
    customer_name: str = ""
    is_departure: bool = False
    delivery_type: str = ""
    vehicle_plan: str = ""


@dataclass
class RouteInput:
    """경로 계산에 사용할 입력 데이터."""

    departure: Location
    waypoints: list[Location]
    source_format: str = "simple"

    def all_locations(self) -> list[Location]:
        return [self.departure, *self.waypoints]

    def valid_waypoint_count(self) -> int:
        return len(self.waypoints)


class InputValidationError(Exception):
    """주소 입력 유효성 검사 실패."""

    def __init__(self, message: str):
        self.message = message
        super().__init__(message)


def _normalize_text(value: object) -> str:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return ""
    return str(value).strip()


def _find_customer_name_column(columns: list[str]) -> str | None:
    for column in CUSTOMER_NAME_COLUMNS:
        if column in columns:
            return column
    return None


def _find_delivery_address_column(columns: list[str]) -> str | None:
    """경로 최적화에 사용할 주소 컬럼(주소1/지역1)을 찾는다."""
    for column in DELIVERY_ADDRESS_PRIMARY_COLUMNS:
        if column in columns:
            return column
    if DELIVERY_ADDRESS_COLUMN in columns:
        return DELIVERY_ADDRESS_COLUMN
    return None


def _is_delivery_format(columns: list[str]) -> bool:
    has_site = DELIVERY_SITE_COLUMN in columns
    has_address = _find_delivery_address_column(columns) is not None
    return has_site and has_address


def _extract_address_from_row(row: pd.Series) -> str:
    """주소1(또는 지역1)만 사용한다. 주소2/지역2는 사용하지 않는다."""
    for column in DELIVERY_ADDRESS_PRIMARY_COLUMNS:
        if column in row.index:
            return _normalize_text(row.get(column, ""))

    return _normalize_text(row.get(DELIVERY_ADDRESS_COLUMN, ""))


def _extract_vehicle_from_row(row: pd.Series) -> str:
    """배차계획1/배차계획/배차계획2 순으로 차량 정보를 읽는다."""
    for column in (
        DELIVERY_VEHICLE_PRIMARY_COLUMN,
        DELIVERY_VEHICLE_COLUMN,
        DELIVERY_VEHICLE_SECONDARY_COLUMN,
    ):
        if column in row.index:
            value = _normalize_text(row.get(column, ""))
            if value:
                return value
    return ""


def _forward_fill_vehicle_columns(df: pd.DataFrame) -> pd.DataFrame:
    """병합 셀 형태의 배차계획 컬럼을 아래 행까지 채운다."""
    working_df = df.copy()
    for column in (
        DELIVERY_VEHICLE_PRIMARY_COLUMN,
        DELIVERY_VEHICLE_COLUMN,
        DELIVERY_VEHICLE_SECONDARY_COLUMN,
    ):
        if column in working_df.columns:
            working_df[column] = working_df[column].ffill()
    return working_df


def format_vehicle_display(location: Location) -> str:
    """화면 표시용 배차계획(차량) 정보."""
    return location.vehicle_plan or "-"


def locations_to_dataframe(locations: list[Location]) -> pd.DataFrame:
    """미리보기용 DataFrame 생성."""
    rows = []
    for location in locations:
        rows.append(
            {
                "순번": location.order,
                "구분": "출발지" if location.is_departure else "경유지",
                "배송구분": location.delivery_type or "-",
                "사이트": location.customer_name or "-",
                "지역(주소)": location.address,
                "배차계획(차량)": format_vehicle_display(location),
            }
        )
    return pd.DataFrame(rows)


def build_route_input_from_text(
    departure_address: str,
    waypoint_addresses: list[str],
    waypoint_customer_names: list[str] | None = None,
) -> RouteInput:
    """텍스트 입력값을 RouteInput으로 변환한다. 빈 경유지는 자동 제외한다."""
    departure = _normalize_text(departure_address)
    if not departure:
        raise InputValidationError("출발지 주소는 필수입니다.")

    customer_names = waypoint_customer_names or []
    waypoints: list[Location] = []
    order = 2

    for index, raw_address in enumerate(waypoint_addresses):
        address = _normalize_text(raw_address)
        if not address:
            continue

        customer_name = ""
        if index < len(customer_names):
            customer_name = _normalize_text(customer_names[index])

        waypoints.append(
            Location(
                order=order,
                address=address,
                customer_name=customer_name,
                is_departure=False,
            )
        )
        order += 1

    if len(waypoints) > MAX_WAYPOINTS:
        raise InputValidationError(
            f"경유지는 최대 {MAX_WAYPOINTS}곳까지 입력할 수 있습니다."
        )

    return RouteInput(
        departure=Location(
            order=1,
            address=departure,
            customer_name="",
            is_departure=True,
        ),
        waypoints=waypoints,
        source_format="simple",
    )


def _merge_delivery_entry(existing: dict[str, str], row: pd.Series) -> None:
    if not existing["customer_name"]:
        existing["customer_name"] = _normalize_text(row.get(DELIVERY_SITE_COLUMN, ""))
    if not existing["delivery_type"]:
        existing["delivery_type"] = _normalize_text(row.get(DELIVERY_TYPE_COLUMN, ""))
    if not existing["vehicle_plan"]:
        existing["vehicle_plan"] = _extract_vehicle_from_row(row)


def parse_delivery_dataframe(df: pd.DataFrame) -> RouteInput:
    """실무 배송자료 형식 DataFrame을 RouteInput으로 변환한다."""
    columns = [str(column).strip() for column in df.columns]
    df = df.copy()
    df.columns = columns

    if not _is_delivery_format(columns):
        missing_hint = "구분, 사이트, 주소1(또는 지역1), 배차계획1(또는 배차계획)"
        raise InputValidationError(
            f"배송자료 필수 컬럼이 없습니다. ({missing_hint})"
        )

    working_df = _forward_fill_vehicle_columns(df.dropna(how="all"))

    address_entries: dict[str, dict[str, str]] = {}
    ordered_addresses: list[str] = []

    for _, row in working_df.iterrows():
        address = _extract_address_from_row(row)
        if not address:
            continue

        if address not in address_entries:
            address_entries[address] = {
                "address": address,
                "customer_name": _normalize_text(row.get(DELIVERY_SITE_COLUMN, "")),
                "delivery_type": _normalize_text(row.get(DELIVERY_TYPE_COLUMN, "")),
                "vehicle_plan": _extract_vehicle_from_row(row),
            }
            ordered_addresses.append(address)
        else:
            _merge_delivery_entry(address_entries[address], row)

    if not ordered_addresses:
        raise InputValidationError("유효한 주소(지역)가 없습니다.")

    if len(ordered_addresses) > MAX_LOCATIONS:
        raise InputValidationError(
            f"고유 방문지는 최대 {MAX_LOCATIONS}곳(출발지 1 + 경유지 {MAX_WAYPOINTS})까지 가능합니다. "
            f"현재 {len(ordered_addresses)}곳입니다. 동일 주소는 1곳으로 묶입니다."
        )

    locations = [
        Location(
            order=index + 1,
            address=address_entries[address]["address"],
            customer_name=address_entries[address]["customer_name"],
            delivery_type=address_entries[address]["delivery_type"],
            vehicle_plan=address_entries[address]["vehicle_plan"],
            is_departure=index == 0,
        )
        for index, address in enumerate(ordered_addresses)
    ]

    departure = locations[0]
    waypoints = [
        Location(
            order=index + 2,
            address=location.address,
            customer_name=location.customer_name,
            delivery_type=location.delivery_type,
            vehicle_plan=location.vehicle_plan,
            is_departure=False,
        )
        for index, location in enumerate(locations[1:])
    ]

    return RouteInput(
        departure=departure,
        waypoints=waypoints,
        source_format="delivery",
    )


def parse_simple_dataframe(df: pd.DataFrame) -> RouteInput:
    """간단 PoC 형식 DataFrame을 RouteInput으로 변환한다."""
    columns = [str(column).strip() for column in df.columns]
    df.columns = columns

    missing_columns = [
        column for column in REQUIRED_SIMPLE_COLUMNS if column not in columns
    ]
    if missing_columns:
        raise InputValidationError(
            f"필수 컬럼이 없습니다: {', '.join(missing_columns)} "
            f"(필요 컬럼: 순번, 주소, 거래처명(선택))"
        )

    customer_name_column = _find_customer_name_column(columns)
    working_df = df.dropna(how="all")

    if len(working_df) > MAX_LOCATIONS:
        raise InputValidationError(
            f"입력 행은 최대 {MAX_LOCATIONS}개(출발지 1 + 경유지 {MAX_WAYPOINTS})까지 가능합니다. "
            f"현재 {len(working_df)}개 행이 있습니다."
        )

    working_df["순번"] = pd.to_numeric(working_df["순번"], errors="coerce")
    if working_df["순번"].isna().any():
        raise InputValidationError("순번 컬럼은 숫자여야 합니다.")

    working_df = working_df.sort_values("순번").reset_index(drop=True)

    locations: list[Location] = []
    for _, row in working_df.iterrows():
        address = _normalize_text(row["주소"])
        if not address:
            continue

        customer_name = ""
        if customer_name_column:
            customer_name = _normalize_text(row.get(customer_name_column, ""))

        order = int(row["순번"])
        locations.append(
            Location(
                order=order,
                address=address,
                customer_name=customer_name,
                is_departure=order == 1,
            )
        )

    if not locations:
        raise InputValidationError("유효한 주소가 없습니다.")

    departure_candidates = [location for location in locations if location.is_departure]
    if not departure_candidates:
        raise InputValidationError("순번 1(출발지) 행이 필요합니다.")

    if len(departure_candidates) > 1:
        raise InputValidationError("출발지(순번 1)는 한 곳만 지정할 수 있습니다.")

    departure = departure_candidates[0]
    waypoints = [location for location in locations if not location.is_departure]

    if len(waypoints) > MAX_WAYPOINTS:
        raise InputValidationError(
            f"경유지는 최대 {MAX_WAYPOINTS}곳까지 입력할 수 있습니다."
        )

    reordered_waypoints = [
        Location(
            order=index + 2,
            address=waypoint.address,
            customer_name=waypoint.customer_name,
            is_departure=False,
        )
        for index, waypoint in enumerate(waypoints)
    ]

    return RouteInput(
        departure=departure,
        waypoints=reordered_waypoints,
        source_format="simple",
    )


def parse_excel(file: BinaryIO | BytesIO) -> RouteInput:
    """엑셀 파일을 파싱하여 RouteInput으로 변환한다."""
    try:
        df = pd.read_excel(file)
    except Exception as exc:
        raise InputValidationError(f"엑셀 파일을 읽을 수 없습니다: {exc}") from exc

    if df.empty:
        raise InputValidationError("엑셀 파일에 데이터가 없습니다.")

    columns = [str(column).strip() for column in df.columns]

    if _is_delivery_format(columns):
        return parse_delivery_dataframe(df)

    if "순번" in columns and "주소" in columns:
        return parse_simple_dataframe(df)

    try:
        if hasattr(file, "seek"):
            file.seek(0)
        delivery_df = pd.read_excel(file, header=DELIVERY_HEADER_ROW)
    except Exception as exc:
        raise InputValidationError(f"엑셀 파일을 읽을 수 없습니다: {exc}") from exc

    delivery_columns = [str(column).strip() for column in delivery_df.columns]
    if _is_delivery_format(delivery_columns):
        return parse_delivery_dataframe(delivery_df)

    raise InputValidationError(
        "지원하지 않는 엑셀 형식입니다. "
        "배송자료 형식(구분, 사이트, 주소1, 배차계획1 등) 또는 "
        "간단 형식(순번, 주소, 거래처명)을 사용해 주세요."
    )
