"""3-account upcoming script preview queue, Coupang link staging, and performance-driven topic ranking."""
from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import threading
from typing import Any
from urllib.parse import quote_plus
from uuid import uuid4

from content_guardrails import ACCOUNT_TO_NICHE
from link_hub import (
    build_monetization_feedback,
    is_coupang_partner_url,
    list_links,
    normalize_account,
    verify_live_url,
)

_QUEUE_LOCK = threading.Lock()
UPCOMING_WINDOW = 3

LIVING_PRODUCT_SEEDS: tuple[dict[str, str], ...] = (
    {
        "key": "drain_odor_trap",
        "category": "욕실",
        "itemKeyword": "실리콘 배수구 냄새차단 트랩",
        "hookTitle": "하수구 올라오는 냄새\n트랩 하나로 끊었어요",
        "scriptOutline": "원룸 욕실 하수구 악취·날파리 고민 → 물 흐를 때만 열리는 실리콘 개폐 구조 → 배수구 내경 치수 사전 측정 필수",
        "honestCon": "구매 전 우리 집 배수구 지름(mm)과 깊이를 자로 꼭 재봐야 들뜸이 없어요.",
    },
    {
        "key": "magnetic_washer_shelf",
        "category": "수납",
        "itemKeyword": "세탁기 옆 자석 틈새 수납선반",
        "hookTitle": "좁은 세탁실 세제통\n옆면에 붙여 끝냈어요",
        "scriptOutline": "바닥에 굴러다니는 세제·섬유유연제 → 타공 없이 붙이는 초강력 자석 선반 → 대용량 통세제는 하중 제한 확인",
        "honestCon": "3L 이상 초대용량 액체세제를 한꺼번에 올리면 자석이 밀릴 수 있어 최대 하중(kg)을 확인하세요.",
    },
    {
        "key": "wall_soap_holder",
        "category": "욕실",
        "itemKeyword": "무타공 물빠짐 자석 비누홀더",
        "hookTitle": "물러 터진 세안 비누\n공중에 띄워 살렸어요",
        "scriptOutline": "비누곽에 고인 물로 무르는 비누 → 공중 자석 고정으로 360도 건조 → 무광 요철 타일은 접착력 사전 확인",
        "honestCon": "울퉁불퉁한 무광 타일이나 줄눈 위에는 흡착판이 떨어질 수 있어 매끈한 면에 붙여야 해요.",
    },
    {
        "key": "under_sink_sliding_rack",
        "category": "주방",
        "itemKeyword": "싱크대 하부장 슬라이딩 2단 정리선반",
        "hookTitle": "싱크대 밑 죽은 공간\n서랍처럼 꺼내 써요",
        "scriptOutline": "안쪽 물건 꺼내다 다 무너지는 하부장 → 슬라이딩 레일 2단 수납 → 배수 호스 위치 간섭 체크",
        "honestCon": "싱크대 중앙 배수관(자바라 호스) 위치와 선반 높이·폭이 겹치지 않는지 먼저 재보세요.",
    },
    {
        "key": "rotating_fridge_tray",
        "category": "주방",
        "itemKeyword": "냉장고 360도 회전 소스 정리 트레이",
        "hookTitle": "냉장고 안쪽 썩는 소스\n돌려서 바로 꺼내요",
        "scriptOutline": "유통기한 지나 버리는 안쪽 양념병 → 360도 회전 원형 트레이로 한눈에 확인 → 냉장고 선반 깊이 확인 필수",
        "honestCon": "원형이라 모서리 남는 공간이 생길 수 있으니 냉장고 선반 앞뒤 깊이(cm)에 맞는 지름을 고르세요.",
    },
    {
        "key": "silicone_microwave_cover",
        "category": "주방",
        "itemKeyword": "접이식 실리콘 전자레인지 덮개",
        "hookTitle": "일회용 랩 계속 쓰세요?\n접이식 덮개로 바꿨어요",
        "scriptOutline": "매번 찢어지고 쓰레기 나오는 비닐랩 → 스팀 구멍 있는 접이식 내열 실리콘 덮개 → 카레·김치 색배임 주의",
        "honestCon": "고추기름이나 카레가 튀면 실리콘에 색이 밸 수 있어 사용 직후 바로 헹구는 게 좋아요.",
    },
    {
        "key": "cable_multitap_box",
        "category": "원룸생활",
        "itemKeyword": "먼지차단 멀티탭 케이블 정리함",
        "hookTitle": "방바닥 어지러운 전선\n상자 하나로 숨겼어요",
        "scriptOutline": "먼지 쌓이고 로봇청소기 걸리는 멀티탭 → 방열 구멍 있는 깔끔한 전선 정리함 → 대형 어댑터 높이 체크",
        "honestCon": "세로로 긴 고속충전 어댑터나 6구 이상 대형 멀티탭은 뚜껑이 안 닫힐 수 있어 내부 길이를 꼭 보세요.",
    },
    {
        "key": "over_door_drying_rack",
        "category": "원룸생활",
        "itemKeyword": "원룸 문걸이 접이식 미니 빨래건조대",
        "hookTitle": "건조대 펴면 꽉 차는 방\n문 뒤에 걸어 해결해요",
        "scriptOutline": "원룸 통로 막는 대형 빨래건조대 → 방문·베란다 걸이형 접이식 건조대 → 방문 두께와 상단 틈 확인",
        "honestCon": "방문 위쪽 틈이 3mm 미만으로 꽉 끼는 문은 걸쇠가 걸려 문이 안 닫힐 수 있어요.",
    },
    {
        "key": "hanging_food_trash_bin",
        "category": "주방",
        "itemKeyword": "싱크대 문걸이 밀폐 음식물 쓰레기통",
        "hookTitle": "허리 숙여 버리던 음쓰\n조리대 바로 밑에 걸어요",
        "scriptOutline": "도마에서 바닥 쓰레기통으로 뚝뚝 떨어지는 국물 → 싱크대 문걸이 밀폐형 통 → 여름철 비우기 주기 관리",
        "honestCon": "밀폐 뚜껑이 있어도 여름철엔 2~3일 이상 두면 냄새가 배니 소형(3~5L)으로 자주 비우는 게 나아요.",
    },
    {
        "key": "bathroom_squeegee_wiper",
        "category": "청소",
        "itemKeyword": "욕실 물기제거 실리콘 스퀴지 걸이형",
        "hookTitle": "샤워 후 딱 15초면\n분홍 물때가 안 생겨요",
        "scriptOutline": "솔질해도 금방 올라오는 욕실 분홍 물때 → 샤워 직후 15초 스퀴지 루틴 → 타일 줄눈 파임 주의",
        "honestCon": "거울·유리·대형 타일엔 최고지만 작은 모자이크 타일은 줄눈 틈새 물기까지 100% 긁히진 않아요.",
    },
    {
        "key": "magnetic_door_key_umbrella",
        "category": "수납",
        "itemKeyword": "현관문 자석 우산꽂이 마스크 키걸이",
        "hookTitle": "나갈 때마다 찾는 차키\n현관문에 딱 붙였어요",
        "scriptOutline": "출근 직전 우산·차키·택배칼 찾기 전쟁 → 철제 현관문 자석 수납 홀더 → 장우산 무게 확인",
        "honestCon": "젖은 무거운 장우산 여러 개를 한꺼번에 걸면 흘러내릴 수 있어 1~2개용 분리형인지 확인하세요.",
    },
    {
        "key": "nonslip_multi_pants_hanger",
        "category": "수납",
        "itemKeyword": "논슬립 스텐 다단 바지걸이 5단",
        "hookTitle": "터질 듯한 원룸 옷장\n바지걸이만 바꿔도 절반",
        "scriptOutline": "옷걸이마다 걸어 꽉 막힌 좁은 붙박이장 → 세로로 접히는 논슬립 스텐 다단 걸이 → 무거운 겨울 청바지 무게감",
        "honestCon": "두꺼운 겨울 기모 바지 5벌을 다 걸면 한쪽이 묵직해져 꺼낼 때 양손으로 잡아야 편해요.",
    },
    {
        "key": "bedside_gap_pocket_shelf",
        "category": "원룸생활",
        "itemKeyword": "침대 매트리스 틈새 꽂이 미니 선반",
        "hookTitle": "협탁 놓기 좁은 침대 옆\n끼워서 폰 자리 만들어요",
        "scriptOutline": "자다 침대 밑으로 떨어지는 폰·안경·리모컨 → 프레임에 끼우는 미니 거치 선반 → 프레임 턱 두께 체크",
        "honestCon": "매트리스만 바닥에 깔고 쓰는 무프레임 구조이거나 프레임 턱이 둥글면 고정이 흔들릴 수 있어요.",
    },
    {
        "key": "silicone_toilet_brush_set",
        "category": "청소",
        "itemKeyword": "벽걸이 물빠짐 실리콘 변기솔 세트",
        "hookTitle": "축축한 플라스틱 변기솔\n실리콘으로 바꾸고 쾌적",
        "scriptOutline": "물 고이고 머리카락 엉키는 일반 변기솔 → 통풍 건조되는 TPR 실리콘 솔 → 묵은 석회 때 세정력 차이",
        "honestCon": "머리카락이 안 엉키고 위생적이지만 오래 굳은 물때는 일반 빳빳한 솔보다 힘을 더 줘야 해요.",
    },
    {
        "key": "window_draft_stopper_tape",
        "category": "원룸생활",
        "itemKeyword": "창문 틈새 바람막이 외풍차단 모헤어 테이프",
        "hookTitle": "보일러 틀어도 추운 방\n창문 틈부터 막았어요",
        "scriptOutline": "난방비만 나오고 우풍 심한 자취방 창틀 → 붙이는 틈새 외풍차단 테이프 → 퇴실 시 끈적임 없는지 확인",
        "honestCon": "전월세 자취방은 퇴거할 때 자국이 남지 않도록 무잔사(리무버블) 접착 테이프인지 꼭 확인하세요.",
    },
)

FINANCE_TOPIC_SEEDS: tuple[dict[str, str], ...] = (
    {
        "key": "monthly_subscription_leak",
        "category": "고정비절약",
        "hookTitle": "안 끄면 매달 8만 원씩\n그냥 빠져나가는 설정 3가지",
        "officialSourceHint": "어카운트인포 자동이체 통합조회 (payinfo.or.kr) · 통신사 앱 부가서비스",
        "scriptOutline": "쓰지도 않는 통신 부가서비스·구독 자동결제·유료 멤버십 → 앱에서 3분 만에 자동결제 해지·점검 → 연 96만 원 체감 절약",
        "honestCon": "통신사 결합할인에 묶인 부가서비스는 해지 전 할인 유지 조건을 먼저 확인해야 요금이 안 올라가요.",
    },
    {
        "key": "boiler_heating_bill_cut",
        "category": "고정비절약",
        "hookTitle": "작년보다 난방비 12만 원\n덜 낸 보일러 설정 3가지",
        "officialSourceHint": "K-가스캐시백 공식 홈페이지 (k-gascashback.or.kr)",
        "scriptOutline": "외출모드 켰다 껐다 하면 오히려 가스비 폭탄 → 평상시보다 2~3도만 낮추기 + 온수 '저/중' 고정 + K-가스캐시백 연동",
        "honestCon": "단열이 약한 구축 원룸은 외출 시 완전히 끄면 재가열 가스 소모가 크니 실내온도 17~18도 유지가 유리해요.",
    },
    {
        "key": "year_end_tax_rent_deduction",
        "category": "세금·연말정산",
        "hookTitle": "집주인 동의 없이 월세\n연 100만 원 돌려받는 법",
        "officialSourceHint": "국세청 홈택스 공식 홈페이지 (hometax.go.kr)",
        "scriptOutline": "자취 직장인 연말정산 최대 환급 항목 → 임대차계약서·주민등록등본·계좌이체 영수증 3종만 준비 → 5년 치 경정청구 가능",
        "honestCon": "임대차계약서 주소지와 주민등록등본상 전입신고 주소가 일치해야 세액공제가 인정돼요.",
    },
    {
        "key": "telecom_25_percent_discount",
        "category": "고정비절약",
        "hookTitle": "약정 끝나고 가만히 두면\n연 30만 원 그냥 버려요",
        "officialSourceHint": "스마트초이스 선택약정 25% 조회 (smartchoice.or.kr)",
        "scriptOutline": "2년 약정 만료 후 정가 그대로 내는 통신비 → 선택약정 25% 1년 재약정 vs 알뜰폰 갈아타기 연간 비용 비교",
        "honestCon": "중도에 알뜰폰으로 이동할 계획이 있다면 2년 대신 1년 약정으로 걸어야 할인반환금 부담이 적어요.",
    },
    {
        "key": "payday_3min_account_split",
        "category": "월급관리",
        "hookTitle": "월급 들어온 날 딱 3분\n통장 쪼개면 돈이 남아요",
        "officialSourceHint": "주거래 은행 앱 자동이체 · CMA/파킹통장 비교 (금융감독원 finlife.fss.or.kr)",
        "scriptOutline": "월급 통장 1개로 쓰면 3일 만에 증발 → 월급날 +1일 자동이체 4통장(고정비·생활비·비상금 파킹·저축) 세팅 순서",
        "honestCon": "처음부터 저축 비율을 60% 넘게 잡으면 중도 해지하기 쉬우니 3개월은 현실적인 비율로 시작하세요.",
    },
    {
        "key": "kpass_transit_annual",
        "category": "지원금",
        "hookTitle": "출퇴근 지하철·버스비\n1년에 36만 원 아끼는 법",
        "officialSourceHint": "K-패스 공식 홈페이지·앱 (korea-pass.kr)",
        "scriptOutline": "월 15회 이상 대중교통 이용자 → 청년 30%·일반 20% 환급 + 서울 기후동행카드와 월 교통비 손익분기점 직관 비교",
        "honestCon": "K-패스 카드를 발급만 받고 공식 앱에 카드 번호를 등록하지 않으면 환급금이 전혀 적립되지 않아요.",
    },
    {
        "key": "sme_youth_tax_cut_90",
        "category": "세금·연말정산",
        "hookTitle": "월급명세서 이 신청 빠지면\n세금 연 150만 원 더 내요",
        "officialSourceHint": "국세청 홈택스 중소기업 취업자 소득세 감면 안내 (hometax.go.kr)",
        "scriptOutline": "만 15~34세 중소기업 재직자 소득세 90% 감면(연 200만 원 한도, 5년간) → 회사 인사팀 제출 1장으로 끝 + 놓쳤으면 경정청구",
        "honestCon": "전문서비스업·금융보험업·병의원 등 일부 제외 업종이 있으니 입사 업종 코드를 먼저 확인하세요.",
    },
    {
        "key": "parking_account_interest_gap",
        "category": "월급관리",
        "hookTitle": "입출금 통장에 500만 원\n그냥 두면 생기는 손해",
        "officialSourceHint": "금융감독원 금융상품한눈에 (finlife.fss.or.kr)",
        "scriptOutline": "연 0.1% 일반 입출금 통장 vs 매일 이자 붙는 파킹통장·CMA → 비상금 500만 원만 옮겨도 연 10~15만 원 차이",
        "honestCon": "우대금리 조건이나 한도 금액(예: 1천만 원 이하만 최고금리)을 꼭 확인하고 예금자보호 여부를 체크하세요.",
    },
    {
        "key": "card_check_golden_ratio",
        "category": "세금·연말정산",
        "hookTitle": "신용카드만 긁으면 연말정산\n환급금 절반 날아가요",
        "officialSourceHint": "국세청 홈택스 연말정산 미리보기 (hometax.go.kr)",
        "scriptOutline": "총급여 25%까지는 혜택 좋은 신용카드 → 25% 초과분부터는 공제율 30% 체크카드·현금영수증으로 갈아타는 황금비율",
        "honestCon": "공과금·통신비·상품권 등 신용카드 소득공제 제외 항목은 25% 실적 합산에서 빠지니 미리 확인하세요.",
    },
)

TOON_DOPAMINE_SEEDS: tuple[dict[str, str], ...] = (
    {
        "key": "toon_quit_boss_nice",
        "category": "사장님·퇴사",
        "hookTitle": "퇴사하겠다고 말했더니\n사장님이 갑자기 착해졌다",
        "recommendedOutfit": "part_time_cafe",
        "scriptOutline": "1p 표지(사장님 돌변 훅) → 2~3p 평소엔 갈구던 사장님이 퇴사 통보 직후 갑자기 밥 사주며 '가족' 타령 → 4~5p 속으로 '진작 잘해주지…' 현타 + 단호한 퇴사 결심 → 6p '1번: 흔들려서 남는다 vs 2번: 뒤도 안 돌아보고 퇴사' 댓글 투표",
        "honestCon": "고조회수(16.5만) 검증 패턴: 사장님·퇴사 사이다 반전 + 4:5 세로형 낱장 5~6장 엄수",
    },
    {
        "key": "toon_work_fast_more_work",
        "category": "직장·억울함",
        "hookTitle": "일 빨리 끝냈더니\n남의 일까지 나한테 왔다",
        "recommendedOutfit": "office_rookie",
        "scriptOutline": "1p 표지(억울한 삐야기) → 2~3p 칼퇴하려고 미친 속도로 끝냈더니 '어? 끝났네? 이것도 좀' → 4~5p 천천히 하는 동기랑 월급은 똑같은 현실 자각 → 6p '1번: 티 안 나게 천천히 vs 2번: 빨리 끝내고 눈치 보기' 댓글 투표",
        "honestCon": "고조회수(5,908) '일을 잘했더니 나만 손해' 직계 후속 패턴",
    },
    {
        "key": "toon_probation_pay_trap",
        "category": "월급·최저시급",
        "hookTitle": "수습 끝났는데 월급이\n그대로인 진짜 이유",
        "recommendedOutfit": "part_time_convenience",
        "scriptOutline": "1p 표지(급여명세서 충격) → 2~3p 3개월 버티고 월급날 기대했는데 입금액 동일 → 4~5p 물어보니 '아 까먹었네' / 계약서 꼼수 팩트체크 → 6p '1번: 바로 따진다 vs 2번: 증거 모아서 노동청' 댓글 투표",
        "honestCon": "고조회수(1.2만) '수습이라 최저시급 90%' 직계 후속 패턴",
    },
    {
        "key": "toon_boss_11pm_text",
        "category": "사장님·알바",
        "hookTitle": "밤 11시에 사장님이\n'내일 쉴 수 있어?' 보냈다",
        "recommendedOutfit": "home_lazy",
        "scriptOutline": "1p 표지(폰 보고 얼어붙은 삐야기) → 2~3p 쉴 수 있냐길래 휴무 주는 줄 알고 설렘 → 4~5p 알고 보니 '내일 쉬는 날이면 대타 좀 나와줘' 급발진 반전 → 6p '1번: 바로 안 읽씹 vs 2번: 가족 행사 핑계' 댓글 투표",
        "honestCon": "DM 공유 폭발형: 알바·직장 단톡방 공포 공감 썰",
    },
    {
        "key": "toon_closing_1min_customer",
        "category": "알바·진상",
        "hookTitle": "마감 1분 전 들어와서\n'잠깐만요' 하는 손님 레전드",
        "recommendedOutfit": "part_time_cafe",
        "scriptOutline": "1p 표지(시계 9:59 + 마감 팻말) → 2~3p 바닥 다 닦고 포스기 끄려는데 문 열고 들어옴 → 4~5p '금방 먹고 갈게요~' 하며 제일 오래 걸리는 메뉴 주문 → 6p '1번: 죄송하지만 마감입니다 vs 2번: 울면서 만들어 준다' 댓글 투표",
        "honestCon": "고조회수(2,382) '퇴근 1분 전 절대 듣고 싶지 않은 말' 직계 후속 패턴",
    },
    {
        "key": "toon_payday_3days_gone",
        "category": "월급·소비공감",
        "hookTitle": "분명 큰 건 안 샀는데\n월급이 3일 만에 증발했다",
        "recommendedOutfit": "home_lazy",
        "scriptOutline": "1p 표지(텅 빈 통장 0원) → 2~3p 월급날 기분 좋게 카드값·월세·배달 몇 번 눌렀을 뿐 → 4~5p 통장 잔액 보고 '내 월급 어디 갔어…' 로그아웃 → 6p '월급 들어오고 며칠 만에 사라지나요? 1번: 3일 컷 vs 2번: 일주일 컷' 댓글 투표",
        "honestCon": "2030 직장인·자취생 DM 공유 최강 공감 주제",
    },
    {
        "key": "toon_family_like_boss",
        "category": "사장님·직장",
        "hookTitle": "'우린 가족 같은 회사야'\n사장님 말의 진짜 번역",
        "recommendedOutfit": "office_rookie",
        "scriptOutline": "1p 표지(웃는 사장님 vs 쎄한 삐야기) → 2~3p '가족 같아서 그래~' = 주말 연락·야근 당연시 → 4~5p 정작 월급·휴가 얘기하면 '회사는 비즈니스지' 태세 전환 → 6p '1번: 가족 같은 회사 vs 2번: 철저히 남남인 회사' 댓글 투표",
        "honestCon": "사이다 어록 번역 포맷 — 친구 태그/DM 공유 유도 강함",
    },
    {
        "key": "toon_cover_shift_trap",
        "category": "알바·억울함",
        "hookTitle": "대타 한 번 해줬더니\n내 고정 근무가 돼버렸다",
        "recommendedOutfit": "part_time_convenience",
        "scriptOutline": "1p 표지(근무표 보고 충격) → 2~3p 착하게 한 번 도와줬더니 다음 주 시간표에 말도 없이 내 이름 박혀 있음 → 4~5p '원래 네가 잘하잖아~' 가스라이팅 → 6p '1번: 바로 못 한다고 선 긋기 vs 2번: 이번 주만 하고 탈주' 댓글 투표",
        "honestCon": "알바생 억울함 공감 + 댓글 토론 폭발형",
    },
    {
        "key": "toon_group_chat_trap",
        "category": "직장·알바",
        "hookTitle": "단톡방에서 절대 먼저\n대답하면 안 되는 질문",
        "recommendedOutfit": "home_lazy",
        "scriptOutline": "1p 표지(단톡방 숫자 1 안 사라짐) → 2~3p '이번 주말 시간 되는 사람~?' 전원 3시간 침묵 눈치게임 → 4~5p 실수로 이모티콘 잘못 눌렀다가 당첨되는 참사 → 6p '1번: 알림 끄고 잠수 vs 2번: 미리 선약 있다고 선수 치기' 댓글 투표",
        "honestCon": "짧은 컷 호흡 + 1초 공감 상황극",
    },
)


def _queue_path() -> Path:
    root = Path(os.getenv("STUDIO_MEDIA_ROOT", "/tmp/studio-media"))
    return root / "upcoming-queue.json"


def _load_queue_store() -> dict:
    path = _queue_path()
    if not path.is_file():
        return {"accounts": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {"accounts": {}}
    except (OSError, ValueError):
        return {"accounts": {}}


def _save_queue_store(store: dict) -> None:
    path = _queue_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(store, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def _extract_metric_num(metrics: Any, key: str) -> float:
    if not isinstance(metrics, dict):
        return 0.0
    entry = metrics.get(key)
    if isinstance(entry, dict) and entry.get("status") == "available" and isinstance(entry.get("value"), (int, float)):
        return float(entry["value"])
    if isinstance(entry, (int, float)):
        return float(entry)
    return 0.0


def summarize_performance_signals(account: str, recent_posts: list[dict] | None = None) -> dict:
    """Compute non-fabricated category & format performance signals from real Studio metrics + Link Hub clicks."""
    norm = account.lstrip("@").strip().lower()
    posts = recent_posts or []
    cat_scores: dict[str, float] = {}
    top_post_title = ""
    top_post_score = -1.0

    try:
        fb = build_monetization_feedback(norm)
    except ValueError:
        fb = {"topCategory": "", "totalClicks": 0, "affiliateClicks": 0, "topPerformingLinks": []}

    top_click_cat = str(fb.get("topCategory") or "")
    if top_click_cat and int(fb.get("totalClicks") or 0) > 0:
        cat_scores[top_click_cat] = cat_scores.get(top_click_cat, 0.0) + 30.0

    for link_item in fb.get("topPerformingLinks") or []:
        clicks = int(link_item.get("clicks") or 0)
        cat = str(link_item.get("category") or "")
        if clicks > 0 and cat:
            cat_scores[cat] = cat_scores.get(cat, 0.0) + min(40.0, clicks * 4.0)

    category_keywords = {
        "주방": ("싱크대", "주방", "설거지", "수저", "냉장고", "전자레인지", "음식물", "조리"),
        "욕실": ("욕실", "하수구", "배수구", "비누", "샤워", "물때", "변기"),
        "수납": ("수납", "정리", "선반", "옷장", "바지", "현관", "서랍"),
        "청소": ("청소", "스퀴지", "먼지", "세탁"),
        "원룸생활": ("원룸", "자취", "멀티탭", "전선", "건조대", "창문", "난방"),
        "지원금": ("지원금", "패스", "교통비", "보조금"),
        "환급금": ("환급", "포인트", "휴면", "건보"),
        "고정비절약": ("할인", "절약", "약정", "요금", "지역화폐", "마일리지"),
        "세금·연말정산": ("연말정산", "세액공제", "공제", "홈택스", "소득세", "세금"),
        "월급관리": ("월급", "통장", "파킹", "CMA", "저축", "이자"),
        "사장님·퇴사": ("사장", "퇴사", "점장", "대타"),
        "직장·억울함": ("직장", "신입", "야근", "단톡방", "손해"),
        "월급·최저시급": ("최저시급", "수습", "월급", "급여"),
        "알바·진상": ("알바", "손님", "마감", "진상"),
    }

    scored_post_count = 0
    reel_count = 0
    carousel_count = 0
    best_reel_title = ""
    best_reel_signal = -1.0
    best_carousel_title = ""
    best_carousel_signal = -1.0
    reel_watch_samples: list[float] = []

    for post in posts:
        text = f"{post.get('title') or ''} {post.get('captionPreview') or ''}"
        fmt = str(post.get("format") or "").upper()
        perf = post.get("performanceScore")
        metrics = post.get("metrics") or {}
        saved = _extract_metric_num(metrics, "saved")
        shares = _extract_metric_num(metrics, "shares")
        follows = _extract_metric_num(metrics, "follows")
        reach = _extract_metric_num(metrics, "reach")
        watch_ms = _extract_metric_num(metrics, "ig_reels_avg_watch_time")
        if fmt == "REEL":
            reel_count += 1
            if watch_ms > 0:
                reel_watch_samples.append(watch_ms / 1000.0)
        elif fmt:
            carousel_count += 1

        signal = 0.0
        if isinstance(perf, (int, float)):
            signal += float(perf)
            scored_post_count += 1
        elif reach > 0:
            if fmt == "REEL":
                # 2026 Reels formula: Sends per Reach (DM shares) + Average Watch Time + Saves
                share_score = min(50.0, (shares / reach) * 1400.0)
                watch_score = min(35.0, (watch_ms / 1000.0) * 3.5) if watch_ms > 0 else 0.0
                save_score = min(15.0, (saved / reach) * 400.0)
                signal += min(100.0, share_score + watch_score + save_score)
            else:
                # 2026 Carousel/Feed formula: Saves per Reach + Sends per Reach + Follows
                save_score = min(45.0, (saved / reach) * 1100.0)
                share_score = min(35.0, (shares / reach) * 1100.0)
                follow_score = min(20.0, (follows / reach) * 1200.0)
                signal += min(100.0, save_score + share_score + follow_score)
            scored_post_count += 1

        title_str = str(post.get("title") or "")
        if signal > top_post_score and title_str:
            top_post_score = signal
            top_post_title = title_str
        if fmt == "REEL" and signal > best_reel_signal and title_str:
            best_reel_signal = signal
            best_reel_title = title_str
        elif fmt != "REEL" and signal > best_carousel_signal and title_str:
            best_carousel_signal = signal
            best_carousel_title = title_str
        if signal > 0:
            for cat, kws in category_keywords.items():
                if any(kw in text for kw in kws):
                    cat_scores[cat] = cat_scores.get(cat, 0.0) + signal * 0.25

    ranked_cats = [c for c, _ in sorted(cat_scores.items(), key=lambda kv: kv[1], reverse=True)]
    best_cat = ranked_cats[0] if ranked_cats else ""
    if best_cat and int(fb.get("totalClicks") or 0) > 0 and best_cat == top_click_cat:
        basis_note = f"실제 링크 클릭 상위 카테고리({best_cat}) 우선 반영"
    elif best_cat and scored_post_count > 0:
        basis_note = f"포맷별 성과(릴스 공유·시청시간 / 캐러셀 저장) 상위({best_cat}) 반영"
    else:
        basis_note = "초기 성과 수집 중 · 전환 검증 필수 주제 우선 배치"

    return {
        "topCategories": ranked_cats[:3],
        "topPostTitle": top_post_title,
        "totalClicks": int(fb.get("totalClicks") or 0),
        "affiliateClicks": int(fb.get("affiliateClicks") or 0),
        "scoredPostCount": scored_post_count,
        "performanceBasis": basis_note,
        "categoryScores": cat_scores,
        "formatBreakdown": {
            "reelCount": reel_count,
            "carouselCount": carousel_count,
            "bestReelTitle": best_reel_title,
            "bestCarouselTitle": best_carousel_title,
            "avgReelWatchSeconds": round(sum(reel_watch_samples) / len(reel_watch_samples), 1)
            if reel_watch_samples else None,
        },
    }


def _already_used_text(account: str, recent_posts: list[dict] | None) -> str:
    chunks: list[str] = []
    for p in (recent_posts or []):
        chunks.append(str(p.get("title") or ""))
        chunks.append(str(p.get("captionPreview") or ""))
    try:
        for item in list_links(account).get("items", []):
            chunks.append(str(item.get("title") or ""))
    except ValueError:
        pass
    return " ".join(chunks).lower()


def _refill_account_cards_locked(
    acct_state: dict,
    account: str,
    niche: str,
    recent_posts: list[dict] | None,
    perf: dict,
) -> None:
    cards: list[dict] = acct_state.setdefault("cards", [])
    skipped: set[str] = set(acct_state.get("skippedKeys") or [])
    published: set[str] = set(acct_state.get("publishedKeys") or [])
    active_keys = {c.get("seedKey", "") for c in cards}
    used_blob = _already_used_text(account, recent_posts)

    seeds = (
        LIVING_PRODUCT_SEEDS
        if niche == "living_item"
        else TOON_DOPAMINE_SEEDS
        if niche == "character_toon"
        else FINANCE_TOPIC_SEEDS
    )
    valid_keys = {s["key"] for s in seeds}
    # Automatically clear outdated cards if seed bank was upgraded (e.g. don.zip_kr redesign)
    cards[:] = [c for c in cards if c.get("seedKey") in valid_keys or c.get("status") == "READY"]
    active_keys = {c.get("seedKey", "") for c in cards}
    cat_scores: dict[str, float] = perf.get("categoryScores") or {}

    def candidate_rank(idx_seed: tuple[int, dict[str, str]]) -> tuple[float, int]:
        idx, seed = idx_seed
        boost = float(cat_scores.get(seed["category"], 0.0))
        return (-boost, idx)

    ordered_seeds = [s for _, s in sorted(enumerate(seeds), key=candidate_rank)]

    def pick_from(pool: list[dict[str, str]], ignore_skipped: bool = False) -> None:
        now_iso = datetime.now(timezone.utc).isoformat()
        for seed in pool:
            if len(cards) >= UPCOMING_WINDOW:
                return
            key = seed["key"]
            if key in active_keys or key in published:
                continue
            if not ignore_skipped and key in skipped:
                continue
            kw_tokens = [tok for tok in seed.get("itemKeyword", seed["hookTitle"]).lower().split() if len(tok) >= 2]
            if kw_tokens and sum(1 for tok in kw_tokens if tok in used_blob) >= max(2, len(kw_tokens)):
                continue
            if niche == "living_item":
                kw = seed["itemKeyword"]
                cards.append({
                    "id": uuid4().hex[:10],
                    "seedKey": key,
                    "category": seed["category"],
                    "hookTitle": seed["hookTitle"],
                    "itemKeyword": kw,
                    "scriptOutline": seed["scriptOutline"],
                    "honestCon": seed["honestCon"],
                    "performanceNote": perf["performanceBasis"],
                    "coupangSearchUrl": f"https://www.coupang.com/np/search?q={quote_plus(kw)}",
                    "partnersHomeUrl": "https://partners.coupang.com/#affiliate/ws/link",
                    "stagedUrl": "",
                    "stagedTitle": "",
                    "status": "WAITING_LINK",
                    "requiresLink": True,
                    "createdAt": now_iso,
                })
            elif niche == "character_toon":
                cards.append({
                    "id": uuid4().hex[:10],
                    "seedKey": key,
                    "category": seed["category"],
                    "hookTitle": seed["hookTitle"],
                    "recommendedOutfit": seed.get("recommendedOutfit", "part_time_cafe"),
                    "scriptOutline": seed["scriptOutline"],
                    "honestCon": seed.get("honestCon", ""),
                    "performanceNote": perf["performanceBasis"],
                    "status": "SCHEDULED_TOPIC",
                    "requiresLink": False,
                    "createdAt": now_iso,
                })
            else:
                cards.append({
                    "id": uuid4().hex[:10],
                    "seedKey": key,
                    "category": seed["category"],
                    "hookTitle": seed["hookTitle"],
                    "officialSourceHint": seed["officialSourceHint"],
                    "scriptOutline": seed["scriptOutline"],
                    "honestCon": seed["honestCon"],
                    "performanceNote": perf["performanceBasis"],
                    "status": "SCHEDULED_TOPIC",
                    "requiresLink": False,
                    "createdAt": now_iso,
                })
            active_keys.add(key)

    pick_from(ordered_seeds, ignore_skipped=False)
    if len(cards) < UPCOMING_WINDOW:
        # Wrap around skipped keys if user cycled through the entire bank
        acct_state["skippedKeys"] = []
        skipped.clear()
        pick_from(ordered_seeds, ignore_skipped=True)

    # Sort READY (user link attached) first for product accounts so linked items always publish next at 8 PM
    if niche == "living_item":
        cards.sort(key=lambda c: (0 if c.get("status") == "READY" else 1, c.get("createdAt", "")))

    for idx, card in enumerate(cards):
        card["slot"] = idx + 1
        card["performanceNote"] = perf["performanceBasis"]


def get_upcoming_scripts(
    account: str,
    recent_posts: list[dict] | None = None,
    series_posts: list[dict] | None = None,
) -> dict:
    norm = account.lstrip("@").strip().lower()
    niche = ACCOUNT_TO_NICHE.get(norm)
    if not niche:
        return {"supported": False, "account": f"@{norm}", "cards": []}

    perf = summarize_performance_signals(norm, recent_posts)

    normalize_account(norm)
    with _QUEUE_LOCK:
        store = _load_queue_store()
        acct_state = store.setdefault("accounts", {}).setdefault(norm, {"cards": [], "skippedKeys": [], "publishedKeys": []})
        _refill_account_cards_locked(acct_state, norm, niche, recent_posts, perf)
        _save_queue_store(store)
        cards_copy = json.loads(json.dumps(acct_state["cards"]))

    ready_count = sum(1 for c in cards_copy if c.get("status") == "READY")
    fallback_msg = (
        "쿠팡 링크가 연결된 카드가 오후 8시에 우선 발행되며(발행 성공 시 프로필 허브 자동 공개), "
        "링크 미입력 날에는 예고 카드를 내일로 이월하고 순수 살림 팁이 자동 게시됩니다."
        if niche == "living_item"
        else "실제 고조회수(1.2만~16.5만)가 검증된 알바·직장·사장님·월급 공감 숏툰 순서대로 오후 8시 자동 발행됩니다."
        if niche == "character_toon"
        else "토스형 화이트 카드 + 월/연 단위 체감 절약 주제로 오후 8시 공식 경로 검증 후 자동 발행됩니다."
    )
    return {
        "supported": True,
        "account": f"@{norm}",
        "niche": niche,
        "requiresLink": niche == "living_item",
        "readyCount": ready_count,
        "fallbackPolicy": fallback_msg,
        "performance": perf,
        "cards": cards_copy,
    }


def attach_coupang_link(account: str, card_id: str, url: str, custom_title: str = "") -> dict:
    norm = normalize_account(account)
    if ACCOUNT_TO_NICHE.get(norm) != "living_item":
        raise ValueError("쿠팡 파트너스 링크 사전 연결은 상품 추천 계정에서만 사용할 수 있습니다.")
    clean_url = (url or "").strip()
    if not is_coupang_partner_url(clean_url):
        raise ValueError("쿠팡 파트너스에서 발급한 링크(https://link.coupang.com/...)만 연결할 수 있습니다.")
    verify_live_url(clean_url)

    with _QUEUE_LOCK:
        store = _load_queue_store()
        acct_state = store.setdefault("accounts", {}).setdefault(norm, {"cards": [], "skippedKeys": [], "publishedKeys": []})
        cards: list[dict] = acct_state.get("cards") or []
        target = next((c for c in cards if c.get("id") == card_id), None)
        if not target:
            raise ValueError("해당 예고 카드를 찾을 수 없습니다. 새로고침 후 다시 선택해 주세요.")
        target["stagedUrl"] = clean_url
        target["stagedTitle"] = (custom_title.strip() or target.get("itemKeyword") or target.get("hookTitle") or "추천 아이템")[:80]
        target["status"] = "READY"
        target["linkedAt"] = datetime.now(timezone.utc).isoformat()
        cards.sort(key=lambda c: (0 if c.get("status") == "READY" else 1, c.get("createdAt", "")))
        for idx, c in enumerate(cards):
            c["slot"] = idx + 1
        _save_queue_store(store)
        saved_card = dict(target)

    return {**get_upcoming_scripts(norm), "card": saved_card}


def clear_coupang_link(account: str, card_id: str) -> dict:
    norm = normalize_account(account)
    with _QUEUE_LOCK:
        store = _load_queue_store()
        acct_state = store.setdefault("accounts", {}).setdefault(norm, {"cards": [], "skippedKeys": [], "publishedKeys": []})
        cards: list[dict] = acct_state.get("cards") or []
        target = next((c for c in cards if c.get("id") == card_id), None)
        if not target:
            raise ValueError("해당 예고 카드를 찾을 수 없습니다.")
        target["stagedUrl"] = ""
        target["stagedTitle"] = ""
        target["status"] = "WAITING_LINK"
        target.pop("linkedAt", None)
        cards.sort(key=lambda c: (0 if c.get("status") == "READY" else 1, c.get("createdAt", "")))
        for idx, c in enumerate(cards):
            c["slot"] = idx + 1
        _save_queue_store(store)
        saved_card = dict(target)
    return {**get_upcoming_scripts(norm), "card": saved_card}


def replace_upcoming_card(account: str, card_id: str, recent_posts: list[dict] | None = None) -> dict:
    norm = account.lstrip("@").strip().lower()
    niche = ACCOUNT_TO_NICHE.get(norm)
    if niche not in ("living_item", "finance_tip", "character_toon"):
        raise ValueError("지원하지 않는 계정입니다.")
    perf = summarize_performance_signals(norm, recent_posts)
    with _QUEUE_LOCK:
        store = _load_queue_store()
        acct_state = store.setdefault("accounts", {}).setdefault(norm, {"cards": [], "skippedKeys": [], "publishedKeys": []})
        cards: list[dict] = acct_state.get("cards") or []
        target = next((c for c in cards if c.get("id") == card_id), None)
        if not target:
            raise ValueError("교체할 예고 카드를 찾을 수 없습니다.")
        cards.remove(target)
        skipped_list: list[str] = list(acct_state.get("skippedKeys") or [])
        if target.get("seedKey") and target["seedKey"] not in skipped_list:
            skipped_list.append(target["seedKey"])
        acct_state["skippedKeys"] = skipped_list
        _refill_account_cards_locked(acct_state, norm, niche, recent_posts, perf)
        _save_queue_store(store)
    return get_upcoming_scripts(norm, recent_posts=recent_posts)


def is_staged_affiliate_url(account: str, url: str) -> bool:
    norm = account.lstrip("@").strip().lower()
    clean = (url or "").strip()
    if not clean:
        return False
    with _QUEUE_LOCK:
        store = _load_queue_store()
        cards = store.get("accounts", {}).get(norm, {}).get("cards") or []
        return any(c.get("status") == "READY" and c.get("stagedUrl") == clean for c in cards)


def get_today_assignment(
    account: str,
    recent_posts: list[dict] | None = None,
    series_posts: list[dict] | None = None,
) -> dict:
    state = get_upcoming_scripts(account, recent_posts=recent_posts, series_posts=series_posts)
    niche = state.get("niche")
    cards = state.get("cards") or []

    if niche == "living_item":
        ready = next((c for c in cards if c.get("status") == "READY" and c.get("stagedUrl")), None)
        if ready:
            return {
                "mode": "affiliate_ready",
                "monetizationType": "affiliate",
                "assignedCard": ready,
                "linkToUse": {
                    "title": ready.get("stagedTitle") or ready.get("itemKeyword"),
                    "url": ready["stagedUrl"],
                    "category": ready.get("category", ""),
                    "is_affiliate": True,
                },
                "instruction": (
                    f"사용자가 모바일 Studio에서 오늘 발행할 아이템('{ready.get('stagedTitle') or ready.get('itemKeyword')}')과 "
                    f"쿠팡 파트너스 링크({ready['stagedUrl']})를 사전 확정했습니다! "
                    "반드시 이 아이템과 후킹 방향(hookTitle/scriptOutline/honestCon)으로 실사 2장을 생성하고, "
                    "monetization_type='affiliate'(피드·릴스 캡션 첫 줄 공정위 문구 필수) 및 linkToUse를 그대로 전달해 발행하세요. "
                    "발행이 성공하면 서버가 프로필 링크 허브에 자동으로 공개합니다."
                ),
            }
        blocked_keywords = [c.get("itemKeyword", "") for c in cards if c.get("itemKeyword")]
        return {
            "mode": "organic_fallback",
            "monetizationType": "organic",
            "carriedOverCards": blocked_keywords,
            "instruction": (
                "오늘 오후 8시까지 쿠팡 파트너스 링크가 연결된 예고 아이템이 없습니다. "
                "모바일에 떠 있는 예고 아이템 3개는 내일로 그대로 이월되므로 절대 오늘 소비하지 마세요. "
                "대신 오늘은 제휴 링크(link) 없이 팔로워와 저장 수를 모으는 순수 자취 살림·수납·청소 꿀팁 "
                "(monetization_type='organic', 마지막 장 ctaKeyword='팔로우하고 저장해 두세요 📌')으로 피드+릴스를 제작·발행하세요."
            ),
        }

    if niche == "finance_tip" and cards:
        first = cards[0]
        return {
            "mode": "scheduled_finance_topic",
            "monetizationType": "organic",
            "assignedCard": first,
            "instruction": (
                f"오늘 예고된 머니집 주제('{first.get('hookTitle')}')를 웹 검색으로 최신 자격·금액·기한과 "
                f"공식 신청처 URL({first.get('officialSourceHint')})을 교차 검증한 뒤 link와 함께 피드+릴스를 제작·발행하세요."
            ),
        }

    if niche == "character_toon" and cards:
        first = cards[0]
        return {
            "mode": "scheduled_dopamine_toon",
            "monetizationType": "organic",
            "assignedCard": first,
            "instruction": (
                f"오늘 예고된 고조회수 검증 삐야기 숏툰 주제('{first.get('hookTitle')}', 추천 의상={first.get('recommendedOutfit')})로 "
                "반드시 세로형(4:5 또는 2:3) 낱장 이미지 5~6장(가로 시트 절대 금지!)을 생성하고, "
                "마지막 장에 '1번 vs 2번' 댓글 투표 질문 + 릴스 전용 0초 훅(reel_hook)·DM 공유 CTA(reel_cta)를 담아 발행하세요."
            ),
        }

    return {
        "mode": "serial_episode",
        "monetizationType": "organic",
        "assignedCard": cards[0] if cards else None,
        "instruction": "get_next_cheongchun_episode()로 정확한 회차 대본을 조회해 연재를 진행하세요.",
    }


def consume_published_assignment(
    account: str,
    used_url: str = "",
    used_title: str = "",
    recent_posts: list[dict] | None = None,
) -> dict | None:
    norm = account.lstrip("@").strip().lower()
    niche = ACCOUNT_TO_NICHE.get(norm)
    if niche not in ("living_item", "finance_tip", "character_toon"):
        return None
    clean_url = (used_url or "").strip()
    clean_title = (used_title or "").strip().lower()
    perf = summarize_performance_signals(norm, recent_posts)

    with _QUEUE_LOCK:
        store = _load_queue_store()
        acct_state = store.setdefault("accounts", {}).setdefault(norm, {"cards": [], "skippedKeys": [], "publishedKeys": []})
        cards: list[dict] = acct_state.get("cards") or []
        matched = None
        if niche == "living_item" and clean_url:
            matched = next((c for c in cards if c.get("stagedUrl") == clean_url), None)
        elif niche in ("finance_tip", "character_toon") and cards:
            matched = next(
                (c for c in cards if c.get("hookTitle", "").splitlines()[0].lower() in clean_title),
                cards[0],
            )
        if not matched:
            return None
        cards.remove(matched)
        pub_keys: list[str] = list(acct_state.get("publishedKeys") or [])
        if matched.get("seedKey") and matched["seedKey"] not in pub_keys:
            pub_keys.append(matched["seedKey"])
        acct_state["publishedKeys"] = pub_keys
        _refill_account_cards_locked(acct_state, norm, niche, recent_posts, perf)
        _save_queue_store(store)
        return dict(matched)
