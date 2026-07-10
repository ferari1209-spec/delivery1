"""배송 경로 최적화 PoC - Streamlit 메인 앱."""

from __future__ import annotations

import sys
from pathlib import Path

# Streamlit Cloud 등 배포 환경에서 프로젝트 루트를 import 경로에 추가
APP_ROOT = Path(__file__).resolve().parent
if str(APP_ROOT) not in sys.path:
    sys.path.insert(0, str(APP_ROOT))

import streamlit as st

_DEPLOY_FILES = (
    "input_handler.py",
    "geocoding.py",
    "routing.py",
    "optimizer.py",
    "pipeline.py",
    "visualization.py",
    "export.py",
    "sample_data.py",
    "ai_assistant.py",
    "secrets_config.py",
)

try:
    from input_handler import (
        MAX_WAYPOINTS,
        InputValidationError,
        build_route_input_from_text,
        locations_to_dataframe,
        parse_excel,
    )
    from ai_assistant import (
        AIAssistantError,
        generate_route_review_comments,
        is_ai_configured,
        suggest_address_refinements,
        summarize_optimized_route,
    )
    from export import create_result_excel
    from geocoding import (
        GeocodingError,
        geocoded_locations_to_rows,
    )
    from pipeline import PipelineError, PipelineResult, execute_pipeline
    from sample_data import (
        SAMPLE_DEPARTURE,
        SAMPLE_WAYPOINTS,
        create_sample_excel_bytes,
        get_sample_route_input,
    )
    from optimizer import (
        OptimizationError,
        optimized_route_to_rows,
    )
    from routing import (
        RoutingError,
        distance_matrix_to_dataframe,
        duration_matrix_to_dataframe,
    )
    from visualization import (
        VisualizationError,
        render_route_map,
    )
except ModuleNotFoundError as exc:
    st.set_page_config(page_title="배송 경로 최적화 - 배포 오류", layout="wide")
    st.error("GitHub 저장소에 필요한 Python 파일이 누락되었습니다.")
    st.code(str(exc))
    st.markdown(
        """
        **GitHub 저장소 루트에 아래 파일을 모두 업로드해 주세요.**

        - `app.py`
        - `requirements.txt`
        - `packages.txt` (빈 파일 — 주석 넣지 마세요)
        - `input_handler.py`, `geocoding.py`, `routing.py`, `optimizer.py`
        - `pipeline.py`, `visualization.py`, `export.py`, `sample_data.py`
        - `ai_assistant.py`, `secrets_config.py`

        `packages.txt`에 한글 주석이 있으면 배포가 실패합니다. 빈 파일로 교체하세요.
        """
    )
    st.stop()

st.set_page_config(
    page_title="배송 경로 최적화",
    page_icon="🚚",
    layout="wide",
)

if "num_waypoints" not in st.session_state:
    st.session_state.num_waypoints = 1
if "route_input" not in st.session_state:
    st.session_state.route_input = None
if "geocoding_result" not in st.session_state:
    st.session_state.geocoding_result = None
if "route_matrix" not in st.session_state:
    st.session_state.route_matrix = None
if "optimized_route" not in st.session_state:
    st.session_state.optimized_route = None
if "route_map" not in st.session_state:
    st.session_state.route_map = None
if "ai_address_suggestion" not in st.session_state:
    st.session_state.ai_address_suggestion = None
if "ai_summary_text" not in st.session_state:
    st.session_state.ai_summary_text = None
if "ai_review_comment" not in st.session_state:
    st.session_state.ai_review_comment = None
if "input_method" not in st.session_state:
    st.session_state.input_method = "텍스트 입력"
if "last_pipeline_signature" not in st.session_state:
    st.session_state.last_pipeline_signature = None

DELIVERY_COLUMN_EXAMPLE = (
    "구분 | 사이트 | 주소1 | 주소2 | 전화번호 | 받는사람 | 품목 | 수량 | 요청자 | "
    "배차계획1 | 출발시간 | 도착요청시간 | 엘베 | 비고 | 배차계획2"
)


def build_route_signature(route_input) -> str:
    """입력 데이터 변경 여부 판별용 서명."""
    parts = [route_input.departure.address]
    parts.extend(location.address for location in route_input.waypoints)
    return "|".join(parts)


def clear_ai_results() -> None:
    st.session_state.ai_address_suggestion = None
    st.session_state.ai_summary_text = None
    st.session_state.ai_review_comment = None


def clear_geocoding_result() -> None:
    st.session_state.geocoding_result = None
    st.session_state.route_matrix = None
    st.session_state.optimized_route = None
    st.session_state.route_map = None
    clear_ai_results()


def clear_route_matrix() -> None:
    st.session_state.route_matrix = None
    st.session_state.optimized_route = None
    st.session_state.route_map = None
    st.session_state.ai_summary_text = None
    st.session_state.ai_review_comment = None


def clear_optimized_route() -> None:
    st.session_state.optimized_route = None
    st.session_state.route_map = None
    st.session_state.ai_summary_text = None
    st.session_state.ai_review_comment = None


def apply_pipeline_result(result: PipelineResult) -> None:
    """파이프라인 실행 결과를 세션에 반영한다."""
    st.session_state.geocoding_result = result.geocoding_result
    st.session_state.route_matrix = result.route_matrix
    st.session_state.optimized_route = result.optimized_route
    st.session_state.route_map = result.route_map
    st.session_state.ai_summary_text = None
    st.session_state.ai_review_comment = None


def load_sample_addresses() -> None:
    """샘플 주소를 입력 폼과 RouteInput에 반영한다."""
    st.session_state.route_input = get_sample_route_input()
    st.session_state.input_method = "샘플 데이터"
    st.session_state.departure_address = SAMPLE_DEPARTURE
    st.session_state.num_waypoints = len(SAMPLE_WAYPOINTS)
    for index, address in enumerate(SAMPLE_WAYPOINTS):
        st.session_state[f"waypoint_address_{index}"] = address
    clear_geocoding_result()


def render_workflow_status() -> None:
    """사이드바 진행 상태 표시."""
    geocoding_done = bool(
        st.session_state.geocoding_result
        and st.session_state.geocoding_result.is_complete
    )
    steps = [
        ("주소 입력", st.session_state.route_input is not None),
        ("지오코딩", geocoding_done),
        ("거리·시간 조회", st.session_state.route_matrix is not None),
        ("최적 순서 계산", st.session_state.optimized_route is not None),
        ("지도 시각화", st.session_state.route_map is not None),
    ]

    st.subheader("진행 상태")
    for label, done in steps:
        icon = "✅" if done else "⬜"
        st.markdown(f"{icon} {label}")


def run_full_pipeline(route_input) -> None:
    """전체 파이프라인을 실행한다."""
    progress = st.progress(0.0, text="전체 최적화 실행 중...")
    status = st.empty()

    def on_progress(current: int, total: int, location) -> None:
        ratio = 0.1 + (0.4 * current / total)
        progress.progress(ratio, text=f"지오코딩 중... ({current}/{total})")
        label = "출발지" if location.is_departure else f"경유지 {location.order - 1}"
        status.caption(f"처리 중: {label} - {location.address}")

    try:
        with st.spinner("지오코딩 → 거리·시간 → 최적화 → 지도 생성 중..."):
            pipeline_result = execute_pipeline(
                route_input,
                include_map=True,
                geocoding_progress=on_progress,
            )
        apply_pipeline_result(pipeline_result)
        progress.progress(1.0, text="완료")
        status.empty()
        progress.empty()

        if pipeline_result.optimized_route is None:
            st.warning(
                "지오코딩은 완료되었으나 경유지가 없어 최적화·지도 생성은 건너뛰었습니다."
            )
        else:
            st.success("전체 최적화가 완료되었습니다. 아래에서 결과를 확인하고 엑셀을 저장하세요.")
            st.balloons()
    except PipelineError as exc:
        progress.empty()
        status.empty()
        st.error(f"[{exc.stage}] {exc.message}")
    except (GeocodingError, RoutingError, OptimizationError, VisualizationError) as exc:
        progress.empty()
        status.empty()
        st.error(getattr(exc, "message", str(exc)))


def render_text_input() -> None:
    """텍스트 방식 주소 입력 UI."""
    st.subheader("텍스트 입력")
    st.caption("출발지는 필수이며, 경유지는 최대 5곳까지 추가할 수 있습니다. 확인 시 이후 단계가 자동 실행됩니다.")

    departure_address = st.text_input(
        "출발지 주소 *",
        placeholder="예: 서울특별시 중구 세종대로 110",
        key="departure_address",
    )

    st.markdown("##### 경유지")
    col_add, col_remove, col_info = st.columns([1, 1, 2])
    with col_add:
        if st.button(
            "➕ 경유지 추가",
            disabled=st.session_state.num_waypoints >= MAX_WAYPOINTS,
            use_container_width=True,
        ):
            st.session_state.num_waypoints += 1
            st.rerun()
    with col_remove:
        if st.button(
            "➖ 경유지 삭제",
            disabled=st.session_state.num_waypoints <= 1,
            use_container_width=True,
        ):
            st.session_state.num_waypoints -= 1
            st.rerun()
    with col_info:
        st.caption(f"현재 경유지 입력칸: {st.session_state.num_waypoints}개 / 최대 {MAX_WAYPOINTS}개")

    waypoint_addresses: list[str] = []
    for index in range(st.session_state.num_waypoints):
        waypoint_addresses.append(
            st.text_input(
                f"경유지 {index + 1}",
                placeholder="예: 서울특별시 종로구 종로 1",
                key=f"waypoint_address_{index}",
            )
        )

    if st.button("입력 확인 및 최적화 실행", type="primary", use_container_width=True):
        try:
            route_input = build_route_input_from_text(
                departure_address=departure_address,
                waypoint_addresses=waypoint_addresses,
            )
            st.session_state.route_input = route_input
            st.session_state.input_method = "텍스트 입력"
            clear_geocoding_result()
            run_full_pipeline(route_input)
            st.session_state.last_pipeline_signature = build_route_signature(route_input)
        except InputValidationError as exc:
            st.session_state.route_input = None
            clear_geocoding_result()
            st.error(exc.message)


def render_excel_input() -> None:
    """엑셀 업로드 방식 주소 입력 UI."""
    st.subheader("엑셀 업로드")
    st.caption("배송자료 확인.xlsx 양식(2행=헤더) 또는 간단 형식 엑셀을 업로드하면 자동 실행됩니다.")

    uploaded_file = st.file_uploader(
        "엑셀 파일 선택",
        type=["xlsx", "xls"],
        help="최대 6행(출발지 1 + 경유지 5)까지 업로드할 수 있습니다.",
    )

    if uploaded_file is not None:
        file_signature = f"{uploaded_file.name}:{uploaded_file.size}"
        try:
            route_input = parse_excel(uploaded_file)
            st.session_state.route_input = route_input
            st.session_state.input_method = "엑셀 업로드"

            if st.session_state.last_pipeline_signature != file_signature:
                clear_geocoding_result()
                run_full_pipeline(route_input)
                st.session_state.last_pipeline_signature = file_signature
            else:
                st.success("엑셀 파일이 적용되었습니다.")
        except InputValidationError as exc:
            st.session_state.route_input = None
            clear_geocoding_result()
            st.error(exc.message)


def render_preview() -> None:
    """확인된 주소 목록 미리보기."""
    route_input = st.session_state.route_input
    if route_input is None:
        st.info("주소를 입력하거나 엑셀 파일을 업로드한 뒤 내용을 확인해 주세요.")
        return

    st.subheader("입력 미리보기")
    preview_df = locations_to_dataframe(route_input.all_locations())
    st.dataframe(preview_df, use_container_width=True, hide_index=True)

    summary_cols = st.columns(3)
    with summary_cols[0]:
        st.metric("입력 방식", st.session_state.input_method)
    with summary_cols[1]:
        st.metric("출발지", "1곳")
    with summary_cols[2]:
        st.metric("유효 경유지", f"{route_input.valid_waypoint_count()}곳")

    if st.button("다시 최적화 실행", key="rerun_full_pipeline"):
        clear_geocoding_result()
        run_full_pipeline(route_input)
        st.session_state.last_pipeline_signature = build_route_signature(route_input)

    st.caption("주소를 수정한 경우 위 버튼으로 다시 실행할 수 있습니다.")


def render_geocoding() -> None:
    """지오코딩 실행 및 결과 표시."""
    route_input = st.session_state.route_input
    if route_input is None:
        return

    st.subheader("지오코딩")
    st.warning(
        "한글 도로명 주소는 대체로 인식되나, 건물명만 입력한 경우 인식률이 낮을 수 있습니다. "
        "가능하면 **도로명 주소**를 입력해 주세요."
    )

    total_locations = len(route_input.all_locations())
    st.caption(
        f"Nominatim 공개 서버 정책에 따라 주소 {total_locations}건 조회 시 "
        f"약 {max(total_locations - 1, 0)}초 이상 소요될 수 있습니다."
    )

    _render_ai_address_assistance(route_input)

    result = st.session_state.geocoding_result
    if result is None:
        return

    if result.succeeded:
        st.markdown("##### 변환 성공")
        st.dataframe(
            geocoded_locations_to_rows(result.succeeded),
            use_container_width=True,
            hide_index=True,
        )

    if result.failed:
        st.markdown("##### 변환 실패")
        for failure in result.failed:
            label = "출발지" if failure.location.is_departure else f"순번 {failure.location.order}"
            st.error(f"**{label}** | {failure.location.address}\n\n{failure.reason}")
        st.info("실패한 주소를 수정한 뒤, 입력 내용을 다시 확인하고 지오코딩을 재실행해 주세요.")

    if result.is_complete:
        st.success(f"지오코딩 완료: 총 {len(result.succeeded)}곳의 좌표를 확보했습니다.")


def render_routing() -> None:
    """거리·시간 매트릭스 조회 및 결과 표시."""
    geocoding_result = st.session_state.geocoding_result
    if geocoding_result is None or not geocoding_result.is_complete:
        return

    st.subheader("거리·시간 조회")
    st.caption(
        "OSRM 공개 서버의 Table API로 모든 지점 쌍의 도로 기준 거리(km)·시간(분)을 "
        "한 번에 조회합니다."
    )

    location_count = len(geocoding_result.succeeded)
    if location_count < 2:
        st.info("거리·시간 조회는 경유지가 1곳 이상 있어야 실행할 수 있습니다.")
        return

    route_matrix = st.session_state.route_matrix
    if route_matrix is None:
        return

    metric_cols = st.columns(3)
    with metric_cols[0]:
        st.metric("조회 지점 수", f"{route_matrix.location_count()}곳")
    with metric_cols[1]:
        pair_count = route_matrix.location_count() * (route_matrix.location_count() - 1)
        st.metric("조회 구간 수", f"{pair_count}개")
    with metric_cols[2]:
        st.metric("API 호출", "1회")

    distance_tab, duration_tab = st.tabs(["거리 매트릭스 (km)", "시간 매트릭스 (분)"])

    with distance_tab:
        st.dataframe(
            distance_matrix_to_dataframe(route_matrix),
            use_container_width=True,
        )

    with duration_tab:
        st.dataframe(
            duration_matrix_to_dataframe(route_matrix),
            use_container_width=True,
        )

    st.success("거리·시간 조회가 완료되었습니다.")


def render_optimization() -> None:
    """최적 방문 순서 계산 및 결과 표시."""
    route_matrix = st.session_state.route_matrix
    if route_matrix is None:
        return

    st.subheader("최적 순서 계산")
    st.caption(
        "출발지는 고정하고 경유지 순서의 모든 경우(최대 120가지)를 비교해 "
        "거리 70% + 시간 30% 가중 점수가 가장 낮은 경로를 선택합니다. (편도, 복귀 없음)"
    )

    waypoint_count = route_matrix.location_count() - 1
    if waypoint_count <= 0:
        st.info("경유지가 없어 순서 최적화를 수행하지 않습니다.")
        return

    optimized_route = st.session_state.optimized_route
    if optimized_route is None:
        return

    metric_cols = st.columns(4)
    with metric_cols[0]:
        st.metric("비교한 순서 수", f"{optimized_route.evaluated_permutation_count}가지")
    with metric_cols[1]:
        st.metric("총 이동거리", f"{optimized_route.total_distance_km} km")
    with metric_cols[2]:
        st.metric("총 이동시간", f"{optimized_route.total_duration_min} 분")
    with metric_cols[3]:
        st.metric("최적 점수", optimized_route.score)

    st.markdown("##### 최적 방문 순서")
    st.dataframe(
        optimized_route_to_rows(optimized_route),
        use_container_width=True,
        hide_index=True,
    )

    visit_order = " → ".join(
        location.address for location in optimized_route.ordered_locations
    )
    st.info(f"권장 방문 경로: {visit_order}")

    st.success("최적 순서 계산이 완료되었습니다.")


def render_visualization() -> None:
    """최적 경로 지도 시각화."""
    optimized_route = st.session_state.optimized_route
    if optimized_route is None:
        return

    st.subheader("지도 시각화")
    st.caption(
        "최적 방문 순서대로 번호 마커를 표시하고, OSRM 도로 경로를 따라 경로선을 그립니다."
    )

    if st.session_state.route_map is not None:
        render_route_map(st.session_state.route_map)
        st.success("지도 시각화가 완료되었습니다.")


def _render_ai_address_assistance(route_input) -> None:
    """지오코딩 전 AI 주소 정제 제안."""
    with st.expander("AI 주소 정제 제안 (선택)", expanded=False):
        if not is_ai_configured():
            st.warning(
                "Gemini API 키가 없습니다. Streamlit Cloud는 **Settings → Secrets**에, "
                "로컬은 `.streamlit/secrets.toml`에 `GEMINI_API_KEY`를 설정해 주세요. "
                "(`secrets.toml.example` 참고)"
            )
            return

        st.caption(
            "입력 주소가 Gemini API로 전송됩니다. 거래처명이 포함된 경우 함께 전송될 수 있습니다. "
            "일일 무료 한도를 모두 사용한 경우 **다음 날(한국 시간 0시 이후)**까지 기다려야 하며, "
            "그때는 **기본 주소 확인 코멘트**가 표시됩니다."
        )

        if st.button("주소 정제 제안 받기", key="ai_address_refine"):
            try:
                with st.spinner("AI가 주소 보정안을 생성하고 있습니다..."):
                    st.session_state.ai_address_suggestion = suggest_address_refinements(route_input)
            except AIAssistantError as exc:
                st.session_state.ai_address_suggestion = None
                st.error(exc.message)

        if st.session_state.ai_address_suggestion:
            st.markdown(st.session_state.ai_address_suggestion)


def _render_ai_result_assistance(optimized_route) -> None:
    """결과 검토 시 AI 요약 및 코멘트."""
    with st.expander("AI 보조 분석 (선택)", expanded=False):
        if not is_ai_configured():
            st.warning(
                "Gemini API 키가 없습니다. Streamlit Cloud는 **Settings → Secrets**에, "
                "로컬은 `.streamlit/secrets.toml`에 `GEMINI_API_KEY`를 설정해 주세요. "
                "(`secrets.toml.example` 참고)"
            )
            return

        st.caption(
            "최적 경로 결과(주소, 거리, 시간, 거래처명)가 Gemini API로 전송됩니다. "
            "일일 무료 한도를 모두 사용한 경우 **다음 날(한국 시간 0시 이후)**까지 기다려야 하며, "
            "그때는 아래 **기본 코멘트**가 표시됩니다."
        )

        col_summary, col_review = st.columns(2)
        with col_summary:
            if st.button("결과 자연어 요약", key="btn_ai_route_summary", use_container_width=True):
                try:
                    with st.spinner("AI가 결과를 요약하고 있습니다..."):
                        st.session_state.ai_summary_text = summarize_optimized_route(optimized_route)
                except AIAssistantError as exc:
                    st.session_state.ai_summary_text = None
                    st.error(exc.message)

        with col_review:
            if st.button("검토 코멘트 생성", key="btn_ai_route_review", use_container_width=True):
                try:
                    with st.spinner("AI가 경로를 검토하고 있습니다..."):
                        st.session_state.ai_review_comment = generate_route_review_comments(
                            optimized_route
                        )
                except AIAssistantError as exc:
                    st.session_state.ai_review_comment = None
                    st.error(exc.message)

        if st.session_state.ai_summary_text:
            st.markdown("##### AI 결과 요약")
            st.info(st.session_state.ai_summary_text)

        if st.session_state.ai_review_comment:
            st.markdown("##### AI 검토 코멘트")
            st.info(st.session_state.ai_review_comment)


def render_result_review_and_export() -> None:
    """결과 검토 및 엑셀 다운로드."""
    optimized_route = st.session_state.optimized_route
    if optimized_route is None:
        return

    st.subheader("결과 검토 및 엑셀 저장")
    st.caption(
        "계산된 최적 순서, 총 거리, 총 시간, 지도를 확인한 뒤 "
        "엑셀 파일로 저장할 수 있습니다."
    )

    summary_cols = st.columns(3)
    with summary_cols[0]:
        st.metric("총 이동거리", f"{optimized_route.total_distance_km} km")
    with summary_cols[1]:
        st.metric("총 이동시간", f"{optimized_route.total_duration_min} 분")
    with summary_cols[2]:
        visit_count = len(optimized_route.ordered_locations)
        st.metric("방문 지점 수", f"{visit_count}곳")

    st.markdown("##### 최적 방문 순서 (최종)")
    st.dataframe(
        optimized_route_to_rows(optimized_route),
        use_container_width=True,
        hide_index=True,
    )

    if st.session_state.route_map is not None:
        st.markdown("##### 경로 지도")
        render_route_map(st.session_state.route_map)
    else:
        st.info("지도를 아직 표시하지 않았다면, 위 '지도 시각화' 섹션에서 지도를 생성해 주세요.")

    _render_ai_result_assistance(optimized_route)

    excel_bytes, filename = create_result_excel(optimized_route)
    st.download_button(
        label="엑셀 다운로드",
        data=excel_bytes,
        file_name=filename,
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        type="primary",
        key="download_excel",
    )

    st.caption(
        "엑셀 컬럼: 순번 / 배송구분 / 사이트 / 지역(주소) / 배차계획(차량) / 구간거리(km) / 구간시간(분)"
    )
    st.success("1차 PoC 전체 흐름(입력 → 최적화 → 지도 시각화 → 결과 저장)이 완료되었습니다.")


st.title("배송 경로 최적화 PoC")
st.markdown(
    """
    출발지와 경유지(최대 5곳)를 입력하고 **확인**을 누르면
    지오코딩 → 최적화 → 지도 시각화까지 자동으로 진행됩니다.
    """
)

with st.sidebar:
    st.header("배송 경로 최적화")
    render_workflow_status()
    st.divider()

    st.subheader("빠른 시작")
    if st.button("샘플 주소 불러오기 및 최적화", use_container_width=True):
        load_sample_addresses()
        run_full_pipeline(st.session_state.route_input)
        st.session_state.last_pipeline_signature = build_route_signature(
            st.session_state.route_input
        )

    st.download_button(
        label="샘플 엑셀 다운로드",
        data=create_sample_excel_bytes(),
        file_name="sample_input.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        use_container_width=True,
    )

    st.divider()
    st.header("안내")
    st.markdown(
        """
        - **출발지:** 1곳 (필수)
        - **경유지:** 최대 5곳
        - **입력 방식:** 텍스트 / 엑셀 업로드
        - **빈 경유지:** 계산에서 자동 제외
        - **지오코딩:** 도로명 주소 권장
        - **AI 보조:** Streamlit Secrets 또는 `.streamlit/secrets.toml`
        - **웹 배포:** [Streamlit Community Cloud](https://share.streamlit.io) + `app.py`
        """
    )
    st.divider()
    st.markdown("**배송자료 엑셀 컬럼 (2행=헤더)**")
    st.code(DELIVERY_COLUMN_EXAMPLE, language="text")
    st.caption("1행은 제목, 2행부터 컬럼명입니다. 경로 최적화 주소는 주소1(또는 지역1)만 사용합니다.")
    st.markdown("**간단 입력 형식**")
    st.code("순번 | 주소 | 거래처명(선택)", language="text")

input_tab_text, input_tab_excel = st.tabs(["텍스트 입력", "엑셀 업로드"])

with input_tab_text:
    render_text_input()

with input_tab_excel:
    render_excel_input()

st.divider()
render_preview()

st.divider()
render_geocoding()

st.divider()
render_routing()

st.divider()
render_optimization()

st.divider()
render_visualization()

st.divider()
render_result_review_and_export()
