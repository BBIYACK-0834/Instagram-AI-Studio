"""Account guardrails, Bbiyagi character lock, and draft validation for Studio MCP."""
from __future__ import annotations

import os
import re

BBIYAGI_CHARACTER_LOCK = {
    "name": "삐야기",
    "account": "yagi_bbi",
    "style_reference_asset": "ai/assets/bbiyagi-style-reference.jpg",
    "immutable_core": (
        "Authentic hand-drawn Korean minimal doodle Instatoon style on a PURE PLAIN WHITE (#FFFFFF) background. "
        "Main character Bbiyagi: cute chubby round butter-yellow chick (#FDE68A) with EXACTLY two thin curved hair-like tuft strokes on top center of head, "
        "tiny black dot eyes (or simple ^ ^ / > < comic eyes), soft pink oval cheek blush, tiny orange beak, stubby yellow arms and feet. "
        "Slightly organic uniform dark-brown felt-tip pen outlines (#3B2E28), 100% FLAT matte pastel solid fills with ZERO shading, ZERO gradients, and ZERO lighting effects."
    ),
    "world_rule": (
        "Only Bbiyagi is a yellow chick. All supporting characters (college friends, parents, professors, coworkers) are drawn as "
        "ultra-simple 2-head-tall Korean doodle humans with simple black dot eyes, soft pink blush, messy-cute short brown/dark hair, "
        "and muted grey/cream casual sweatshirts or hoodies. "
        "Each image is ONE individual 4:5 vertical Instagram slide ready to post directly (do NOT combine multiple pages into a multi-column contact sheet). "
        "The slide sits on a pure white (#FFFFFF) background enclosed by ONE thin rounded-corner dark-brown (#3B2E28) outer frame (with one horizontal thin divider line only when the page has top/bottom sub-cuts), "
        "minimal 1-2 flat props max (e.g., plain grey laptop, door '301', paper timetable, simple KakaoTalk bubble), "
        "clean white hand-drawn speech bubbles, and a clean white rounded-rectangle narration box at the bottom. Zero cluttered backgrounds."
    ),
    "negative_rules": (
        "NO detailed room backgrounds, NO bookshelves, NO windows with scenery, NO cherry-blossom borders, NO top episode banners, "
        "NO sunlight beams or god-rays, NO airbrush shading, NO gradients, NO 3D gloss, NO yellow sparkle clusters, "
        "NO realistic details, NO middle-aged looking college friends."
    ),
    "outfit_presets": {
        "part_time_cafe": "wearing a pastel lavender short-sleeve tee under a simple flat white apron",
        "part_time_convenience": "wearing a flat pastel mint vest over a white tee",
        "campus_daily": "wearing a simple flat cream hoodie (#FAF7F0) and muted grey backpack (#A3A3A3)",
        "home_lazy": "wearing simple flat beige/pink cozy loungewear or tucked under a pastel pink blanket",
        "office_rookie": "wearing a flat light-blue shirt with a simple lanyard",
        "outing_casual": "wearing a flat sage-green cardigan over a white tee",
    },
    "thumbnail_safe_zone": (
        "4:5 (1080x1350) 캔버스 기준, 프로필 3:4 그리드 크롭 시 좌우 글자 잘림 방지를 위해 "
        "제목·말풍선 등 핵심 텍스트는 반드시 좌우 100px 안쪽 안전 영역에 배치할 것."
    ),
}

ACCOUNT_TO_NICHE = {
    "yagi_bbi": "character_toon",
    "home.pick_kr": "living_item",
    "don.zip_kr": "finance_tip",
}

def product_accounts(raw: str) -> set[str]:
    accounts = set()
    for entry in raw.split(","):
        if not entry.strip():
            continue
        handle = entry.strip().removeprefix("@").lower()
        if (not re.fullmatch(r"[a-z0-9_][a-z0-9_.]{0,29}", handle)
                or ".." in handle or handle.endswith(".")):
            raise ValueError("STUDIO_PRODUCT_ACCOUNTS에 올바른 Instagram 계정명을 입력하세요.")
        accounts.add(handle)
    return accounts


for handle in sorted(product_accounts(os.getenv("STUDIO_PRODUCT_ACCOUNTS", ""))):
    ACCOUNT_TO_NICHE.setdefault(handle, "living_item")


BANNED_AI_PHRASES = (
    "완벽한 해결책",
    "혁신적인",
    "삶의 질이 수직 상승",
    "삶의 질 수직상승",
    "놓치면 후회하는",
    "지금 바로 확인해보세요",
    "여러분, 안녕하세요",
    "여러분 안녕하세요",
    "~를 제공합니다",
    "제공합니다",
    "연동 확인 필요",
    "AI 일러스트",
    "AI로 제작",
    "AI 생성",
    "AI 창작",
    "AI 이미지",
    "AI가 그린",
    "인공지능으로 제작",
    "TODO",
    "TBD",
)

BANNED_EXAGGERATED_CLAIMS = (
    "항균 99.9%",
    "완벽 살균",
    "100% 완치",
    "무조건 빠짐",
    "무조건 돈 버는",
    "확정 고수익",
    "원금 보장",
    "무조건 수익",
    "지금 매수",
    "급등 종목",
)

BANNED_INFORMAL_ENDINGS = (
    "한번 봐",
    "해봐",
    "써봐",
    "사봐",
    "올려봐",
    "챙겨봐",
    "비교해봐",
    "비워보자",
    "정리해봐",
    "확인해봐",
)

FTC_DISCLOSURE_MARKERS = (
    "#협찬",
    "#광고",
    "쿠팡 파트너스",
    "수수료를 제공받습니다",
    "수수료를 제공받을 수 있습니다",
    "브랜드커넥트",
    "원고료를 제공받아",
    "제품을 제공받아",
)

NICHE_GUIDELINES = {
    "character_toon": {
        "account": "@yagi_bbi",
        "name": "@yagi_bbi 삐야기 현실 생존툰 (1단계 숏툰 성장 → 2단계 《청춘일기》 장편)",
        "target_signal": "DM 공유(친구 태그/전송) + 토론형 댓글 참여",
        "growth_strategy": (
            "1단계(팔로워 300→3,000~5,000명): 주 4~5회 단발성 4~6컷 공감·소비 숏툰 + 같은 컷 15초 릴스툰 병행. "
            "2단계(5,000명 돌파 후): 프로필 고정 게시물로 《청춘일기》 장편 론칭 및 네이티브 PPL·이모티콘·굿즈 수익화."
        ),
        "fast_10k_hooks": [
            "[급발진/상황 제시] 퇴근 1분 전 절대 듣고 싶지 않은 말",
            "[유형 저격] 일요일 밤마다 가슴 답답한 K-직장인 특징",
            "[결말 숨김/오픈루프] 상사한테 이 소리 듣고 진짜 그만둘 뻔했어요",
            "[짠내 소비 공감] 분명 큰 건 안 샀는데 월급이 3일 만에 사라진 이유",
            "[도발/토론 유도] 솔직히 이건 내가 예민한 거 아니죠?",
        ],
        "internal_copy_arc": [
            "1장(표지 훅): 2줄 이내 매운맛 상황 제목 + 삐야기 과장 표정 (좌우 100px 안전여백)",
            "2장(두 번째 표지/재노출 대비): 1장을 안 보고 2장부터 봐도 바로 이해되는 공감 상황 빌드업",
            "3~4장(티키타카 속도전): 설명조 금지, '헐/진짜?/아니' 같은 짧은 구어체(말풍선 20자 이내) + 2단 컷(toon_2panel) 반전",
            "5장(뼈 때리는 독백/해결): '아… 또 나만 진심이었지' 또는 자연스러운 생활 해결템 연결",
            "6장(댓글 토론장 CTA): 정답을 내리지 않고 '1 vs 2 선택형 질문'으로 댓글창 폭발 유도",
        ],
        "story_bridge": [
            "스토리 1컷: 오늘 툰에서 가장 뼈 때리는 컷 캡처 + 투표 스티커 ('나만 이래? [완전 내 얘기] vs [난 아님]')",
            "스토리 2컷: 오늘 툰 보러가기 링크/피드 공유",
        ],
        "character_lock": BBIYAGI_CHARACTER_LOCK,
        "instagram": {
            "format": "4~6장 캐러셀 (4:5 1080x1350, 본문은 상단·하단 2단 컷 권장, 썸네일 좌우 100px 안전 여백 필수)",
            "hook_examples": [
                "퇴근 1분 전 절대 듣고 싶지 않은 말",
                "월급 들어온 지 3일 만에 사라진 이유",
                "일을 잘했더니 나만 손해였다",
            ],
            "slide_structure": [
                "1장(썸네일): 2줄 이내(줄당 12자 이하) 상황 훅 + 삐야기 표정 클로즈업 (좌우 100px 안전 여백 준수)",
                "2~4장(전개): 상단 컷(상황 빌드업) + 하단 컷(반전/감정 폭발 + 나레이션 박스), 말풍선 1개당 20자 이내",
                "5장(해결/현타): 뼈 때리는 결론 또는 자연스러운 꿀팁·소비 해결(광고 티 금지)",
                "6장(댓글 유도 CTA): 반드시 '1 vs 2 선택형 댓글 질문' 삽입 (예: '퇴근 1분 전 손님 vs 오픈 10분 전 문 두드리는 손님, 뭐가 더 싫어요? 1 vs 2 👇')",
            ],
            "banned_rules": [
                "절대 Python/Pillow/SVG 도형으로 캐릭터나 배경을 그리지 말 것 (반드시 내장 이미지 생성 도구 사용 후 render_and_save_carousel_draft로 렌더링)",
                "단순 감성 일기·교훈적 설교·뜬금없는 정보 나열 금지",
                "삐야기 외 다른 동물 캐릭터 혼용 금지 (주변 인물은 모두 SD 사람 캐릭터로 통일)",
                "이미지 안에 AI로 한글 텍스트 직접 생성 금지 (말풍선·제목은 render_and_save_carousel_draft가 깔끔하게 합성)",
            ],
            "human_touch": "만화 대사·독백은 자연스러운 반말/구어체, 마지막 댓글 질문과 캡션은 친근한 해요체로 통일 + [내 한 줄 코멘트] 자리 확보.",
        },
    },
    "living_item": {
        "account": "@home.pick_kr",
        "name": "@home.pick_kr 살림집 | 자취·생활 꿀템 추천 (쿠팡 → 공구 → 협찬 전환형)",
        "target_signal": "저장(Save) + 프로필 링크 클릭(쿠팡 24시간 쿠키 룰 극대화)",
        "fast_10k_hooks": [
            "[고백/반전형] 자취 5년 차가 진심으로 후회해요… 이거 왜 이제 샀죠?",
            "[실수 지적형] 아직도 수세미 받침대 물때 매주 닦으세요?",
            "[시간·비용 단축형] 1만 원대 투자로 주방 청소 시간 절반 줄인 정착템",
            "[오픈루프/단점 예고형] 솔직히 단점도 있는데, 그래도 추천하는 이유 (7장 공개)",
            "[비교 대조형] 다이소 vs 쿠팡 직접 써보고 살아남은 정착템만",
        ],
        "internal_copy_arc": [
            "1장(풀블리드 포토 커버): 자연광 실사 + 2줄 이내 구어체 훅 (부드러운 해요체)",
            "2장(두 번째 표지 + 오픈루프): 1장 없이 봐도 공감되는 불편 3가지 + '단점은 뒤에서 솔직하게 알려드릴게요'",
            "3~5장(핵심 가치 1장 1메시지): 상단 62% 실사 사진 + 하단 '시간/수고 절감' 중심 1줄 결론 + 1줄 부연 (25단어 이내)",
            "6장(Value Framing 2단 비교): 기존 방식의 고통/시간 vs 바꾼 뒤 변화 직관 대조",
            "7장(단점 선공개 — 전환 1위 치트키): '이런 분은 비추천해요' 솔직 단점 1개 + 구매 전 사이즈/가격 체크 2개 (광고 피로감 제거)",
            "8장(오픈루프 회수 CTA): '최저가·상세 옵션은 프로필 링크 [NN번]에 정리해 뒀어요' + 저장 유도",
        ],
        "story_bridge": [
            "스토리 1컷(공감 투표): 비포/애프터 사진 + 투표 스티커 ('우리 집도 이래요? [완전 공감] vs [정리 시급]')",
            "스토리 2컷(솔직 1줄 평): '광고 같아서 반신반의했는데, [단점 1개] 빼면 가격값 톡톡히 해요'",
            "스토리 3컷(직행 링크 스티커): 프로필 링크 허브 URL 스티커 ('오늘 소개한 [NN번] 바로 보기 ↗')",
        ],
        "visual_style": (
            "웜 아이보리(#F6F4EF) + 딥세이지(#2D5A4C) + 자연광 포토퍼스트 에디토리얼 톤. "
            "불필요한 영문 장식·구분선·중복 라벨 제거, 본문 피처 장은 상단 62% 풀블리드 사진 + 하단 38% 짧은 구어체 텍스트."
        ),
        "sourcing_filter": [
            "가격대 5천~5만 원대 (쿠팡 24시간 쿠키 룰 극대화: 대중적이고 장바구니에 쉽게 담기는 소소한 꿀템으로 대량 클릭 유도)",
            "3초 안에 Before/After가 눈으로 이해되는 생활 문제 해결템 (찌든 때·공간 부족·정리 스트레스 직격)",
            "얼굴 노출 없이 제품 클로즈업·비교표만으로 설득 가능 (색조·패션·먹방 제외)",
            "주방·욕실·수납·청소·자취 소형가전 우선 + 정보 결핍(호기심 갭: 상세 스펙·최저가는 프로필 링크 번호로 유도)",
        ],
        "instagram": {
            "format": "8장 고정 캐러셀 (4:5 1080x1350, 포토퍼스트 커버 + 2단 비교 카드 + 블러 포토 CTA)",
            "hook_examples": [
                "싱크대 물때, 진작 바꿀걸 그랬어요",
                "자취 5년차가 돈 버리고 정착한 주방 꿀템 3가지",
                "좁은 원룸 수납, 이거 하나로 정리 끝냈어요",
            ],
            "slide_structure": [
                "1장(풀블리드 포토 커버): 자연광 실사 사진 + 구어체 2줄 훅 (줄당 12자 이내)",
                "2장(공감 체크): 불편 상황 3가지 (각 30자 이내, 미스와이프 재노출용 서브 훅)",
                "3~5장(핵심 3가지): 상단 62% 사진 + 하단 번호(01~03)·한 줄 결론·1줄 부연",
                "6장(좌/우 2단 비교 카드): 기존 방식 vs 추천 제품 3항목 직관 비교",
                "7장(사기 전 체크): 사이즈·가격대·솔직한 주의사항 3줄 (신뢰도 상승)",
                "8장(블러 포토 CTA): 저장 유도 + 프로필 링크 바로가기 안내 (예: '프로필 링크 [01번] 바로 보기' — DM 자동화 연동 전까지 댓글 DM 약속 금지)",
            ],
            "banned_rules": [
                "절대 Python/Pillow/SVG 도형으로 주방·제품·싱크대를 그리지 말 것 (반드시 내장 이미지 생성 도구로 실사 사진 1~2장 생성 후 render_and_save_carousel_draft 호출)",
                "슬라이드 안에 '※ DM 자동발송 연동 확인 필요' 같은 내부 작업 메모 문구 출력 절대 금지",
                "AI 보고서체 금지 ('완벽한 해결책', '삶의 질 수직상승', '~를 제공합니다')",
                "검증 안 된 과장/의료 효능 금지 ('항균 99.9%', '완벽 살균', '영구적')",
                "캡션 맨 첫 줄('더보기' 이전) 공정위 대가성 문구 누락 금지",
            ],
            "human_touch": "반말('해봐', '올려') 금지! 반드시 친근하고 정돈된 '부드러운 해요체'('진작 바꿀걸 그랬어요', '손이 덜 가요')로 통일 + [실사용 한 줄 평] 자리 확보.",
        },
    },
    "finance_tip": {
        "account": "@don.zip_kr",
        "name": "@don.zip_kr 머니집 | 지원금·재테크·생활절약 (고단가 금융·CPA·저장형)",
        "target_signal": "압도적 저장률 + 공식 신청 링크/비교표 프로필 링크 전환",
        "fast_10k_hooks": [
            "[손실 회피 + 숫자] 최대 53%, 출퇴근 교통비 신청 안 하면 그냥 날려요",
            "[마감 임박형] 이번 달 마감! 몰라서 못 받는 2030 정부지원금 3가지",
            "[금액 대비형] 월 3분만 투자하면 1년에 30만 원 굳는 고정비 절약법",
            "[타깃 저격형] 무주택 청년·직장인이라면 무조건 체크할 환급금 리스트",
            "[경각심형] 아직도 일반 카드로 내세요? 연 28만 원 손해 보는 중이에요",
        ],
        "internal_copy_arc": [
            "1장(대형 숫자 커버): 핵심 금액/비율 대형 숫자 + 손실회피 2줄 훅",
            "2장(두 번째 표지/자격 체크): '혹시 해당되는데 모르고 있나요?' 대상자 체크리스트 3개",
            "3장(혜택 요약): 대상별 금액·비율 숫자로 3줄 정리 (스크린샷/저장 유발 구간)",
            "4장(초간단 신청 3단계): 공식 신청처 기준 1→2→3단계",
            "5장(연간 금액 Value Framing): 안 챙겼을 때(0원) vs 챙겼을 때(연 OO만 원) 2단 비교",
            "6장(탈락 방지 주의사항 — 신뢰 치트키): 자주 실수해서 못 받는 포인트 3개 + 마감일·기준 시점",
            "7장(저장 + 직행 CTA): '까먹기 전에 저장해 두고, 프로필 링크 [NN번]에서 바로 신청하세요'",
        ],
        "story_bridge": [
            "스토리 1컷(자격 투표): '혹시 이번 달 교통비/지원금 챙기셨나요? [이미 신청함] vs [아직 몰랐음]'",
            "스토리 2컷(직행 링크 스티커): 공식 신청 링크 허브 스티커 ('[NN번] 1분 만에 신청하기 ↗')",
        ],
        "visual_style": (
            "딥네이비(#0F172A) + 트러스트 블루(#1D4ED8) + 클린 화이트(#F7F9FC) 핀테크 에디토리얼 톤. "
            "1장은 대형 숫자 커버(예: 최대 53%, 연 28만 원), 5장은 연간 절약액 2단 비교 카드."
        ),
        "sourcing_filter": [
            "구체적인 금액·비율·절약액이 숫자로 떨어지는 주제만 선정",
            "공식 신청처(정부24, 복지로, 홈택스, K-패스 등)와 자격 조건·마감일 확인 필수",
            "추상적 부자 명언·출처 불명 루머·특정 종목 추천 절대 제외",
        ],
        "instagram": {
            "format": "7장 고정 캐러셀 (4:5 1080x1350, 대형 숫자 커버 + 3단계 요약 + 연간 비교 카드)",
            "hook_examples": [
                "최대 53%, 출퇴근 교통비 신청 안 하면 그냥 날려요",
                "안 챙기면 1년에 30만 원 손해 보는 직장인 환급금",
                "신청 마감 임박! 청년·직장인 지원금 1분 체크",
            ],
            "slide_structure": [
                "1장(대형 숫자 커버): 핵심 금액/비율 대형 숫자 + 2줄 손실회피 훅",
                "2장(자격 체크): 해당 대상 체크리스트 3개 (항목당 35자 이내)",
                "3장(혜택 요약): 대상별 금액·비율 3줄 정리",
                "4장(신청 방법): 공식 신청처 기준 3단계 초간단 요약",
                "5장(좌/우 2단 비교): 안 챙겼을 때 vs 챙겼을 때 연간 금액 비교",
                "6장(주의사항): 탈락·실수하기 쉬운 포인트 3가지",
                "7장(네이비 CTA): 저장 유도 + 프로필 링크 공식 신청처 바로가기 안내 (예: '프로필 링크에서 공식 신청하기' — DM 자동화 연동 전까지 댓글 DM 약속 금지)",
            ],
            "banned_rules": [
                "절대 Python/Pillow 도형으로 카드뉴스를 직접 그리지 말고 render_and_save_carousel_draft 도구로 공식 핀테크 템플릿을 렌더링할 것",
                "특정 주식·코인 매수 추천, 확정 고수익·원금 보장 등 유사투자자문 위반 표현 절대 금지",
                "기준 시점·공식 신청처 누락 및 확인 안 된 수치 추정 금지",
                "제휴 링크 포함 시 캡션 맨 첫 줄 대가성 문구 누락 금지",
            ],
            "human_touch": "반말 금지! 차분하고 신뢰감 있는 '해요체' 정보 요약 유지 + 공식 신청처·기준 시점 명시.",
        },
    },
}


def build_bbiyagi_prompt(
    outfit: str,
    expression: str,
    scene: str,
    supporting_characters: str = "",
) -> dict:
    presets = BBIYAGI_CHARACTER_LOCK["outfit_presets"]
    if outfit not in presets:
        raise ValueError(f"Unknown outfit preset: {outfit}")
    outfit_desc = presets[outfit]
    parts = [
        BBIYAGI_CHARACTER_LOCK["immutable_core"],
        f"Outfit: {outfit_desc}.",
        f"Pose & Expression: {expression.strip()}.",
        f"Scene & Background: {scene.strip()}.",
    ]
    if supporting_characters.strip():
        parts.append(
            f"Supporting characters: {supporting_characters.strip()} "
            f"({BBIYAGI_CHARACTER_LOCK['world_rule']})"
        )
    else:
        parts.append(BBIYAGI_CHARACTER_LOCK["world_rule"])
    parts.append(BBIYAGI_CHARACTER_LOCK["negative_rules"])
    return {
        "account": "@yagi_bbi",
        "outfit": outfit,
        "outfitDescription": outfit_desc,
        "masterReferenceSheet": "assets/bbiyagi-master-sheet.jpg",
        "assembledPrompt": " ".join(parts),
        "thumbnailSafeZone": BBIYAGI_CHARACTER_LOCK["thumbnail_safe_zone"],
    }


def validate_draft_guardrails(
    account: str,
    title: str,
    caption: str,
    slides: list[str] | None = None,
    monetization_type: str = "organic",
    uses_ai_media: bool = False,
) -> dict:
    norm_account = account.lstrip("@").strip().lower()
    niche = ACCOUNT_TO_NICHE.get(norm_account)
    violations: list[dict] = []
    suggestions: list[str] = []

    if not niche:
        violations.append({
            "gate": "account_identity",
            "severity": "error",
            "message": f"지원하지 않는 계정입니다: {account}",
        })

    slides = slides or []
    full_text = "\n".join([title, caption, *slides])

    # Gate 1: Title length & 3:4 grid crop safe-zone check
    title_lines = [line.strip() for line in title.strip().splitlines() if line.strip()]
    if len(title_lines) > 2:
        violations.append({
            "gate": "layout_safe_zone",
            "severity": "warning",
            "message": f"썸네일 제목이 {len(title_lines)}줄입니다. 2줄 이내로 줄여야 모바일/그리드에서 잘리지 않습니다.",
        })
    if any(len(line) > 15 for line in title_lines):
        violations.append({
            "gate": "layout_safe_zone",
            "severity": "warning",
            "message": "썸네일 제목 중 15자를 초과하는 줄이 있습니다. 줄당 12~14자 이내로 축약하세요.",
        })

    # Gate 2: Banned AI phrases
    found_ai = [p for p in BANNED_AI_PHRASES if p in full_text]
    if found_ai:
        violations.append({
            "gate": "human_tone",
            "severity": "warning",
            "message": f"AI 티 나는 금지 표현이 감지되었습니다: {', '.join(found_ai)}",
        })
        suggestions.append("보고서체 대신 자연스러운 한국인 해요체('진작 바꿀걸 그랬어요', '은근히 귀찮잖아요')로 교체하세요.")

    # Gate 2b: Informal tone (반말) check on living & finance accounts
    if niche in ("living_item", "finance_tip"):
        found_informal = [p for p in BANNED_INFORMAL_ENDINGS if p in full_text]
        if found_informal:
            violations.append({
                "gate": "tone_consistency",
                "severity": "warning",
                "message": f"@{norm_account}는 부드러운 해요체 계정인데 반말 표현이 감지되었습니다: {', '.join(found_informal)}",
            })
            suggestions.append("반말('해봐', '비교해봐')을 부드러운 해요체('해 보세요', '비교해 보세요')로 통일하세요.")

    # Gate 2c: Slide density & hashtag spam check
    dense_slides = [idx + 1 for idx, s in enumerate(slides) if len(s.strip()) > 180]
    if dense_slides:
        violations.append({
            "gate": "mobile_readability",
            "severity": "warning",
            "message": f"슬라이드 {dense_slides}번의 글자 수가 180자를 초과해 모바일에서 답답해 보입니다.",
        })
        suggestions.append("각 슬라이드는 핵심 문장 위주로 120~150자 이내로 줄이세요.")

    hashtags = re.findall(r"#[^\s#]+", caption)
    if len(hashtags) > 10:
        violations.append({
            "gate": "hashtag_spam",
            "severity": "warning",
            "message": f"해시태그가 {len(hashtags)}개로 너무 많습니다 (권장 5~8개, 10개 초과는 스팸 신호).",
        })
        suggestions.append("핵심 니치 해시태그 5~8개만 남기고 나머지는 정리하세요.")

    # Gate 3: Exaggerated / medical / illegal financial claims
    found_claims = [p for p in BANNED_EXAGGERATED_CLAIMS if p in full_text]
    if found_claims:
        violations.append({
            "gate": "policy_risk",
            "severity": "error",
            "message": f"섀도우밴·표시광고법·유사투자자문 위험 표현 감지: {', '.join(found_claims)}",
        })

    # Gate 4: FTC first-line disclosure check
    first_line = next((line.strip() for line in caption.splitlines() if line.strip()), "")
    if monetization_type in ("affiliate", "sponsored", "group_buy"):
        if not any(marker in first_line for marker in FTC_DISCLOSURE_MARKERS):
            violations.append({
                "gate": "ftc_compliance",
                "severity": "error",
                "message": "수익형(제휴/협찬/공구) 게시물인데 캡션 맨 첫 줄('더보기' 이전)에 공정위 대가성 문구가 없습니다.",
            })
            if monetization_type == "affiliate":
                suggestions.append("캡션 첫 줄에 '이 포스팅은 쿠팡 파트너스(또는 제휴 마케팅) 활동의 일환으로 일정액의 수수료를 제공받습니다.'를 추가하세요.")
            else:
                suggestions.append("캡션 첫 줄에 '#협찬' 또는 '#광고' 표기를 추가하세요.")

    # Gate 5: Account-specific conversion & engagement checks
    if norm_account == "yagi_bbi":
        if "?" not in full_text and "vs" not in full_text.lower() and "댓글" not in full_text:
            violations.append({
                "gate": "engagement_cta",
                "severity": "warning",
                "message": "@yagi_bbi 마지막 컷/캡션에 댓글을 유도하는 질문('1 vs 2' 선택형 질문 등)이 없습니다.",
            })
            suggestions.append("마지막 컷에 가볍게 고를 수 있는 '1 vs 2 선택형 댓글 질문'을 추가하세요.")
    elif niche in ("living_item", "finance_tip"):
        if not any(k in full_text for k in ("프로필", "링크", "댓글", "DM", "저장")):
            violations.append({
                "gate": "conversion_cta",
                "severity": "warning",
                "message": f"@{norm_account} 게시물에 저장 또는 프로필 링크 이동 CTA가 누락되었습니다.",
            })
            suggestions.append("마지막 장과 캡션에 '프로필 링크에서 바로 확인하세요' + 저장 유도를 넣으세요.")
        if niche == "living_item":
            if not any(k in full_text for k in ("단점", "아쉬", "주의", "체크", "비추천", "확인")):
                violations.append({
                    "gate": "honest_trust",
                    "severity": "warning",
                    "message": f"@{norm_account} 초안에 '솔직한 단점·구매 전 체크사항'이 없습니다. 1만~2만 계정은 단점 선공개가 구매전환율을 크게 높입니다.",
                })
                suggestions.append("7장(요약)에 '이런 분은 비추천해요' 또는 '구매 전 꼭 확인할 치수/주의사항' 1줄을 추가하세요.")
        if niche == "finance_tip":
            if not re.search(r"\d+", title):
                violations.append({
                    "gate": "finance_hook",
                    "severity": "warning",
                    "message": "@don.zip_kr 썸네일 제목에 구체적 숫자(금액·비율·기한)가 없습니다.",
                })
            if not any(src in full_text for src in ("공식", "정부24", "복지로", "홈택스", "K-패스", "앱", "홈페이지", "신청")):
                violations.append({
                    "gate": "finance_trust",
                    "severity": "warning",
                    "message": "@don.zip_kr 게시물에 공식 신청처·신청 경로 안내가 빠져 있습니다.",
                })
                suggestions.append("공식 신청처(정부24, 복지로, 공식 앱 등)와 기준 시점을 본문·캡션에 명시하세요.")

    # Conversion & Hook Strength Score (0-100) based on fast-to-10k micro-creator benchmarks
    score = 100
    for v in violations:
        score -= 25 if v["severity"] == "error" else 12
    # Bonus checks for high-conversion elements
    has_hook_trigger = bool(re.search(r"\d+|\?|왜|아직도|안 하면|진작|손해|절대|단점", title))
    if not has_hook_trigger:
        score -= 10
        suggestions.append("1장 썸네일 훅에 구체적 숫자, 질문('?'), 손실회피('안 하면'), 또는 공감 고백('진작') 중 하나를 넣으면 클릭률이 올라갑니다.")
    score = max(0, min(100, score))

    has_error = any(v["severity"] == "error" for v in violations)
    has_warning = any(v["severity"] == "warning" for v in violations)
    status = "REJECT" if has_error else ("REWRITE" if has_warning else "PASS")

    return {
        "status": status,
        "conversionScore": score,
        "account": f"@{norm_account}" if norm_account else account,
        "niche": niche or "unknown",
        "violationCount": len(violations),
        "violations": violations,
        "fixSuggestions": suggestions,
    }
