"""《청춘일기》 long-form Instatoon script repository & automatic episode progress tracker for @yagi_bbi."""
from __future__ import annotations

import re
from typing import Any

SERIES_BIBLE = {
    "seriesTitle": "청춘일기",
    "protagonist": "삐야기 (스무 살 대학 새내기, 노란 버터색 병아리 #FDE68A, 머리 위 가느다란 곡선 깃털 2가닥, 갈색 펜선 #3B2E28)",
    "recurringCast": [
        "친구 A (20대 초반 2등신 낙서체 대학 동기, 장난기 많고 먼저 약속 잡는 스타일)",
        "친구 B (20대 초반 2등신 낙서체 대학 동기, 현실적 팩폭 담당, 같이 놀 때는 제일 적극적)",
        "엄마 (따뜻하고 현실적인 잔소리 담당, 2등신 낙서체 사람 캐릭터)",
    ],
    "styleLock": (
        "순백(#FFFFFF) 배경, 얇은 갈색 펜 테두리(#3B2E28), 무광 단색 파스텔, 그라데이션·반짝이·복잡한 배경 0%. "
        "각 페이지는 4:5 세로형 낱장 완제품(총 6장)이며, 2~5페이지는 상단 컷·하단 컷 2분할로 구성해 10페이지 원본 대본의 모든 대사를 누락 없이 담는다."
    ),
    "chapterRoadmap": [
        "CHAPTER 01 (EP.01~08): 나는 어른이 되었다 — 스무 살 대학 입학·새내기 친구·MT·축제·돌계단·텅장·첫 기말고사",
        "CHAPTER 02 (EP.09~16): 어른의 무게를 겪기 시작했다 — 여름방학 바다 여행을 위한 첫 알바·첫 월급·바다 여행",
        "CHAPTER 03 (EP.17~24): 혼자 살아보기로 했다 — 학교 앞 5평 첫 자취방·공과금 충격·엄마 택배·집들이",
        "CHAPTER 04 (EP.25~32): 흔들리면서도 걷는 중 — 2~3학년 조별과제·친구의 휴학·진로 고민·다시 모인 돌계단",
        "CHAPTER 05 (EP.33~40): 진짜 어른의 시작 — 졸업·취준·첫 출근 사원증·사회초년생 생존기 (시즌 1 완결)",
        "SEASON 2 (EP.41+): 어른 삐야기의 현실 생존 일상 — 사회초년생·자취생 삐야기와 친구 A·B의 계절·트렌드 반영 무한 공감 연재",
    ],
}

# Planned story beats for CHAPTER 02 ~ CHAPTER 05 (EP.09 ~ EP.40) so the long-form saga continues
# seamlessly for 40 full episodes, followed by Season 2 infinite daily continuation (EP.41+).
EXTENDED_CHAPTER_BEATS: dict[int, dict[str, str]] = {
    # CHAPTER 02. 어른의 무게를 겪기 시작했다 (여름방학 첫 알바 & 바다 여행)
    9: {"chapter": "CHAPTER 02. 어른의 무게를 겪기 시작했다", "title": "인생 첫 알바 면접", "outfit": "campus_daily",
        "beat": "바다 여행 자금을 모으기 위해 난생처음 이력서를 써서 카페 면접을 보는 삐야기. 긴장해서 횡설수설하지만 성실한 눈빛으로 합격!"},
    10: {"chapter": "CHAPTER 02. 어른의 무게를 겪기 시작했다", "title": "첫 출근, 포스기 앞 멘붕", "outfit": "part_time_cafe",
         "beat": "연보라 티+흰 앞치마 유니폼을 입고 첫 출근. 아아·라떼 주문이 몰려오자 포스기 앞에서 식은땀을 흘리지만 선배의 도움으로 첫날을 버텨낸다."},
    11: {"chapter": "CHAPTER 02. 어른의 무게를 겪기 시작했다", "title": "마감 1분 전 손님", "outfit": "part_time_cafe",
         "beat": "밤 9시 59분 마감 청소를 다 끝냈는데 문이 열리며 '아이스 아메리카노 6잔에 휘핑 잔뜩요!' 현실 알바생 공감 폭발 편."},
    12: {"chapter": "CHAPTER 02. 어른의 무게를 겪기 시작했다", "title": "퇴근 버스에서 느낀 무게", "outfit": "part_time_cafe",
         "beat": "온몸이 뻐근한 채 밤늦은 버스에 기대 창밖을 보는 삐야기. '돈 버는 건 생각보다 쉽지 않구나' 부모님 생각이 문득 나는 밤."},
    13: {"chapter": "CHAPTER 02. 어른의 무게를 겪기 시작했다", "title": "인생 첫 월급날", "outfit": "outing_casual",
         "beat": "통장에 찍힌 생애 첫 알바 월급! 숫자를 몇 번이고 다시 보며 감격하고, 바다 여행 적금을 따로 빼놓는 뿌듯한 하루."},
    14: {"chapter": "CHAPTER 02. 어른의 무게를 겪기 시작했다", "title": "엄마에게 드린 첫 선물", "outfit": "home_lazy",
         "beat": "첫 월급으로 사 온 작은 케이크와 선물. 엄마가 '아이고 우리 딸 다 컸네' 하며 웃자 삐야기도 괜히 코끝이 찡해진다."},
    15: {"chapter": "CHAPTER 02. 어른의 무게를 겪기 시작했다", "title": "우리가 번 돈으로 간 바다", "outfit": "outing_casual",
         "beat": "친구 A·친구 B와 각자 알바해서 모은 돈으로 떠난 여름 바다 여행! 파도 앞에서 사진 찍고 웃으며 고생이 눈 녹듯 사라진다."},
    16: {"chapter": "CHAPTER 02. 어른의 무게를 겪기 시작했다", "title": "조금 단단해진 스무 살 (CHAPTER 02 END)", "outfit": "campus_daily",
         "beat": "여름방학이 끝나고 개강을 앞둔 삐야기. 자유에는 노력이 따른다는 걸 배운 2학기의 시작. (다음 챕터 예고: 첫 자취방!)"},

    # CHAPTER 03. 혼자 살아보기로 했다 (첫 자취 생존기)
    17: {"chapter": "CHAPTER 03. 혼자 살아보기로 했다", "title": "내 첫 5평 원룸 계약", "outfit": "outing_casual",
         "beat": "통학 왕복 3시간을 끝내고 학교 앞 작은 원룸을 계약한 삐야기. 좁지만 온전히 내 공간이라는 생각에 설렘 폭발."},
    18: {"chapter": "CHAPTER 03. 혼자 살아보기로 했다", "title": "이삿날 밤의 짜장면", "outfit": "home_lazy",
         "beat": "이삿짐 박스들 사이 바닥에 앉아 친구 A·B와 나눠 먹는 짜장면. 친구들이 돌아간 뒤 찾아온 첫 고요함과 해방감."},
    19: {"chapter": "CHAPTER 03. 혼자 살아보기로 했다", "title": "자취 첫 달 고지서 충격", "outfit": "home_lazy",
         "beat": "월세·관리비·전기세·가스비 고지서를 보고 굳어버린 삐야기. '집에서는 공짜인 줄 알았던 물과 전기가 다 돈이었구나...'"},
    20: {"chapter": "CHAPTER 03. 혼자 살아보기로 했다", "title": "엄마의 반찬 택배 상자", "outfit": "home_lazy",
         "beat": "현관 앞에 도착한 거대한 택배. 김치·밑반찬·과일·메모('밥 굶지 마라')를 꺼내 보며 혼자 울컥하는 자취생의 밤."},
    21: {"chapter": "CHAPTER 03. 혼자 살아보기로 했다", "title": "자취 요리와 배달앱의 유혹", "outfit": "home_lazy",
         "beat": "'오늘은 무조건 해 먹는다!' 선언하고 마트에서 장 봐왔지만 결국 설거지가 귀찮아 배달앱을 켜는 현실 자취 공감 편."},
    22: {"chapter": "CHAPTER 03. 혼자 살아보기로 했다", "title": "혼자 아픈 밤", "outfit": "home_lazy",
         "beat": "감기 몸살로 이불 속에서 끙끙 앓는데 약 사다 줄 사람이 없는 밤. 편의점에서 죽을 사 들고 오며 처음으로 본가가 그리워진다."},
    23: {"chapter": "CHAPTER 03. 혼자 살아보기로 했다", "title": "5평 자취방 집들이 대소동", "outfit": "home_lazy",
         "beat": "친구 A·B가 휴지와 간식을 들고 쳐들어온 첫 집들이. 좁아서 어깨가 닿는데도 시끄럽고 웃겨서 외로움이 싹 사라진다."},
    24: {"chapter": "CHAPTER 03. 혼자 살아보기로 했다", "title": "좁지만 내 공간이 생긴다는 것 (CHAPTER 03 END)", "outfit": "home_lazy",
         "beat": "어느새 나만의 루틴으로 정돈된 5평 원룸. 서툴지만 혼자서도 꽤 잘 살아가고 있는 삐야기."},

    # CHAPTER 04. 흔들리면서도 걷는 중 (대학 중반, 팀플, 우정, 진로 고민)
    25: {"chapter": "CHAPTER 04. 흔들리면서도 걷는 중", "title": "선배가 되어버린 삐야기", "outfit": "campus_daily",
         "beat": "새 학기 캠퍼스에서 강의실 못 찾아 헤매는 새내기를 도와주며 '나도 저럴 때가 있었는데' 1년 전의 자신을 떠올린다."},
    26: {"chapter": "CHAPTER 04. 흔들리면서도 걷는 중", "title": "사라진 조별과제 조원을 찾아서", "outfit": "campus_daily",
         "beat": "발표 전날까지 읽씹하는 조원 때문에 결국 삐야기가 새벽에 PPT를 완성하는 대학생 만국공통 팀플 참사 편."},
    27: {"chapter": "CHAPTER 04. 흔들리면서도 걷는 중", "title": "각자의 속도가 달라지기 시작했다", "outfit": "campus_daily",
         "beat": "친구 A가 휴학하고 어학연수/인턴을 준비한다는 소식. 늘 셋이 붙어 있던 시간이 영원하지 않다는 걸 처음 실감한다."},
    28: {"chapter": "CHAPTER 04. 흔들리면서도 걷는 중", "title": "나만 멈춰 있는 기분", "outfit": "home_lazy",
         "beat": "SNS 속 자격증·대외활동·인턴 소식을 보며 밤늦게 침대에서 불안해지는 삐야기. '나는 뭘 잘할 수 있을까?'"},
    29: {"chapter": "CHAPTER 04. 흔들리면서도 걷는 중", "title": "새벽 편의점 컵라면", "outfit": "part_time_convenience",
         "beat": "과제와 편의점 야간 알바를 병행하며 새벽 공기를 마시는 삐야기. 뜨거운 컵라면 국물 한 모금에 다시 힘을 낸다."},
    30: {"chapter": "CHAPTER 04. 흔들리면서도 걷는 중", "title": "돌계단에서 다시 만난 셋", "outfit": "outing_casual",
         "beat": "오랜만에 학교 돌계단에 모여 치킨을 먹는 삐야기·친구 A·친구 B. 각자 고민은 많아졌지만 함께 웃으면 여전히 스무 살 같다."},
    31: {"chapter": "CHAPTER 04. 흔들리면서도 걷는 중", "title": "일단 부딪혀 보기로 했다", "outfit": "campus_daily",
         "beat": "고민만 하던 공모전·포트폴리오에 용기 내어 첫 발을 내딛는 삐야기. 완벽하지 않아도 시작했다는 것만으로 마음이 가벼워진다."},
    32: {"chapter": "CHAPTER 04. 흔들리면서도 걷는 중", "title": "흔들리면서도 앞으로 (CHAPTER 04 END)", "outfit": "campus_daily",
         "beat": "어느새 대학 생활의 끝자락에 선 삐야기. 불안하지만 지난 시간들이 나를 여기까지 데려왔음을 느낀다."},

    # CHAPTER 05. 진짜 어른의 시작 (졸업, 취준, 사회초년생 첫 출근 — 시즌 1 완결)
    33: {"chapter": "CHAPTER 05. 진짜 어른의 시작", "title": "학사모 쓰고 졸업 사진", "outfit": "outing_casual",
         "beat": "친구 A·B, 부모님과 캠퍼스 정문에서 졸업 사진을 찍는 삐야기. EP.01 입학 첫날과 대비되는 뭉클한 성장 장면."},
    34: {"chapter": "CHAPTER 05. 진짜 어른의 시작", "title": "불합격 문자와 밤늦은 자소서", "outfit": "home_lazy",
         "beat": "'아쉽게도 이번 채용에는…' 문자에 고개가 푹 숙어지지만, 마음을 추스르고 다시 노트북을 여는 취준생 삐야기."},
    35: {"chapter": "CHAPTER 05. 진짜 어른의 시작", "title": "최종 합격! 엄마 나 붙었어!", "outfit": "home_lazy",
         "beat": "드디어 뜬 최종 합격 화면! EP.01 대학 합격 때처럼 엄마에게 달려가 외치는 '엄마!!! 나 붙었어!' 수미상관 감동 편."},
    36: {"chapter": "CHAPTER 05. 진짜 어른의 시작", "title": "첫 출근 지옥철과 사원증", "outfit": "office_rookie",
         "beat": "하늘색 셔츠에 사원증을 목에 걸고 첫 출근! 만원 지하철에 끼어 찌그러지면서도 사원증을 쓰다듬는 사회초년생 삐야기."},
    37: {"chapter": "CHAPTER 05. 진짜 어른의 시작", "title": "'이거 금방 하죠?' 신입의 속마음", "outfit": "office_rookie",
         "beat": "선배의 '간단한 거라 금방 하죠?'에 웃으며 '네!' 대답하고 자리로 돌아와 식은땀 흘리며 검색하는 신입사원 공감 편."},
    38: {"chapter": "CHAPTER 05. 진짜 어른의 시작", "title": "점심시간이 제일 행복한 이유", "outfit": "office_rookie",
         "beat": "오전 내내 영혼이 털렸다가 점심 메뉴 고르고 아이스 아메리카노 한 잔 들고 산책하며 살아나는 직장인 삐야기."},
    39: {"chapter": "CHAPTER 05. 진짜 어른의 시작", "title": "스무 살의 나에게 보내는 편지", "outfit": "home_lazy",
         "beat": "퇴근 후 5평 자취방 창밖 노을을 보며 EP.01의 어설펐던 스무 살 삐야기를 떠올린다. '그때의 나야, 덕분에 잘 자랐어.'"},
    40: {"chapter": "CHAPTER 05. 진짜 어른의 시작", "title": "오늘도 어른으로 살아가는 중 (시즌 1 완결)", "outfit": "office_rookie",
         "beat": "주말 저녁 다시 모인 삐야기·친구 A·친구 B. 여전히 완벽한 어른은 아니지만 매일을 웃으며 버텨내는 청춘의 기록. (시즌 2 일상편 예고!)"},
}

# Exact user-authored CHAPTER 01 scripts (EP.01 ~ EP.08), structured into 6 full-res 4:5 Instagram pages
# (Page 1 cover + Pages 2~5 top/bottom 2-cut splits + Page 6 warm ending) so zero dialogue is lost
# while staying safely within ChatGPT's 6-image single-turn unattended generation limit.
CHAPTER_01_EPISODES: dict[int, dict[str, Any]] = {
    1: {
        "episode": 1,
        "code": "EP.01",
        "chapter": "CHAPTER 01. 나는 어른이 되었다",
        "title": "나는 어른이 되었다",
        "outfit": "campus_daily",
        "pages": [
            "1p(표지): 상단 '청춘일기', 가방 메고 대학 정문 앞에 선 설레는 삐야기, 하단 'EP.01 나는 어른이 되었다'",
            "2p(상·하 2컷): 상단 게임하는 어린 삐야기 엄마 '이제 그만하고 자야지.' 삐야기 '아~ 조금만 더!' / 하단 이불 속 '나도 빨리 어른 되고 싶다.'",
            "3p(상·하 2컷): 상단 어른 상상(밤늦게 게임·친구들과 놀기) 나레이션 '어릴 때 내가 생각했던 어른은 뭐든 자기 마음대로 할 수 있는 사람이었다.' / 하단 대학 합격 화면 '엄마!!! 나 붙었어!' 부모님과 기뻐함",
            "4p(상·하 2컷): 상단 옷 고르기 & 시간표 확인 '목요일 수업 하나? 금요일 공강?! 이게 대학생?' / 하단 캠퍼스 첫 등교 나레이션 '이제는 가고 싶은 곳을 가고 듣고 싶은 수업을 듣는다.'",
            "5p(상·하 2컷): 상단 301호 잘못 들어감 교수님 '3학년 전공 수업 시작하겠습니다.' 삐야기 '…….' / 하단 복도에서 첫 친구 '강의실 찾으세요?' '저도 모르겠어요.' '학식 어디 있는지 아세요?' '그것도 모르겠는데요.'",
            "6p(엔딩): 귀가 버스 안 친구 문자 보며 웃는 삐야기. 나레이션 '아직 아는 것보다 모르는 것이 훨씬 많았지만, 앞으로 어떤 일이 일어날지 기대됐다. 그렇게 스무 살이 된 나는, 어른이 되었다.'",
        ],
        "commentQuestion": "여러분은 스무 살 첫날에 어떤 실수 하셨어요?",
    },
    2: {
        "episode": 2,
        "code": "EP.02",
        "chapter": "CHAPTER 01. 나는 어른이 되었다",
        "title": "우리 무슨 과였더라?",
        "outfit": "campus_daily",
        "pages": [
            "1p(표지): 상단 '청춘일기', 처음 만난 2등신 낙서체 대학 동기 친구들과 어색하게 식탁에 앉아 있는 삐야기, 하단 'EP.02 누구보다 쉽게 대학 친구 만드는 방법'",
            "2p(상·하 2컷): 상단 학과 신입생 모임 테이블. 친구 A '어디서 오셨어요?' 삐야기 '경기도에서 왔어요.' 친구 B '아~' (정적, 음식만 바라봄) / 하단 친구 B '다들 몇 살이에요?' '스무 살이에요.' '그럼 말 놓을까?' 삐야기 '네.' 친구 B '…….' 삐야기 '아, 응.'",
            "3p(상·하 2컷): 상단 시간표 비교. 친구 A '너 이 교수님 수업 들어?' 삐야기 '어! 너도?' 친구 B '나도 있는데.' 셋이 폰 들이밀며 '야, 그럼 같이 앉자!' / 하단 식사 대화. 친구 A '왜 이 학과 왔어?' 친구 B '성적 맞춰서.' 친구 A '나도.' 삐야기 '나는 예전부터 가고 싶었어' (잠깐 정적) 친구 B '뭐 왔으면 된 거 아니겠어?!' 셋이 폭소",
            "4p(상·하 2컷): 상단 단체 채팅방 이름 변화('신입생 모임' → '학점은 알아서' → '오늘 뭐 먹냐') / 하단 학교 도착 폰 메시지. 친구 A '어디냐?' 삐야기 '학교 도착.' 친구 B '학식 ㄱ?' 삐야기 'ㄱㄱ.' 자연스럽게 당연해진 사이",
            "5p(상·하 2컷): 상단 공강 3시간. 친구 A '뭐 하지?' 삐야기 '카페?' 친구 B '피시방?' 친구 A '일단 밥부터 먹자.' (이미 밥 먹고 나온 식당 앞) 삐야기 '우리 방금 먹었잖아.' / 하단 캠퍼스 걸으며 웃는 셋. 친구 A '내일도 같이 밥 먹자.' 친구 B '내일 수업 없는데?' 삐야기 '그럼 놀러 나오면 되지.'",
            "6p(엔딩): 헤어지며 '내일 봐!' '응!' 돌아가는 길에 이미 새 약속 올라오는 단톡방 보며 웃는 삐야기. 하단 나레이션 박스: '며칠 전까지만 해도 이름조차 몰랐던 사람들이었다. 그런데 이제는 학교에 가면 누구를 만날지 생각하지 않아도 됐다.'",
        ],
        "commentQuestion": "여러분 대학교 동기 단톡방 이름은 뭐였어요?",
    },
    3: {
        "episode": 3,
        "code": "EP.03",
        "chapter": "CHAPTER 01. 나는 어른이 되었다",
        "title": "집에 가기 싫은 밤",
        "outfit": "campus_daily",
        "pages": [
            "1p(표지): 상단 '청춘일기', 밤늦게까지 2등신 낙서체 친구 A·B와 웃고 떠드는 삐야기(심플한 밤 별/가로등 최소 소품), 하단 'EP.03 집에 가기 싫은 밤'",
            "2p(상·하 2컷): 상단 마지막 수업 끝. 친구 A '야, 오늘 뭐 하냐?' 삐야기 '딱히?' 친구 B '술?' 삐야기 '안 먹을라 했어?' 가방 챙기는 셋 / 하단 첫 술자리. 친구 A '내일 아침 수업 있지 않냐?' 친구 B '오늘 적당히 먹고 들어가자.' 셋이 고개 끄덕임",
            "3p(상·하 2컷): 상단 시간 경과. 친구 A '이거만 먹고 가자.' 친구 B '안주 남았는데?' 삐야기 '그럼 한 병만 더?' 친구 A '노래방 갈 사람?' 전원 거수 / 하단 노래방에서 마이크 잡고 우는 삐야기. 친구 A '네가 왜 거기서 울어?' 삐야기 '가사가 너무 좋아.' 친구 B '너 연애도 안 하잖아.' 삐야기 '그래서 슬픈 거야.'",
            "4p(상·하 2컷): 상단 새벽 대학가. 친구 A '배고프지 않냐?' 친구 B '해장국?' 삐야기 '가자.' 나레이션 '누가 먼저 집에 가자고 할 때까지 계속 놀고 싶었다.' / 하단 새벽 PC방 앞. 친구 A '우리 몇 시 수업이더라?' 친구 B '아홉 시.' 삐야기 '…….' '밤샘?' 친구 B '고.' 근거 없는 자신감",
            "5p(상·하 2컷): 상단 오전 9시 20분 알람 울리는 폰 보고 경악해 PC방에서 튀어나가는 삐야기 '……?' / 하단 단톡방 확인. 삐야기 '학교 왔어?' 친구 A '방금 일어남.' 친구 B '지금 택시.' 강의실 나란히 앉은 다크서클 3인방",
            "6p(엔딩): 수업 끝난 뒤. 삐야기 '오늘은 진짜 일찍 들어간다.' 친구 A 'ㅇㅈ.' 친구 B '근데 저녁에 고기 먹을래?' (정적) 삐야기 '몇 시?' 하단 나레이션 박스: '그때는 잠자는 시간이 아까울 정도로 매일이 재미있었다.'",
        ],
        "commentQuestion": "1교시 있는 날 밤새고 수업 들어가 본 적 있으신가요?",
    },
    4: {
        "episode": 4,
        "code": "EP.04",
        "chapter": "CHAPTER 01. 나는 어른이 되었다",
        "title": "대학생의 첫 MT",
        "outfit": "outing_casual",
        "pages": [
            "1p(표지): 상단 '청춘일기', 자기 몸만한 커다란 여행 가방을 멘 삐야기와 신난 친구 A·B, 하단 'EP.04 대학생의 첫 MT'",
            "2p(상·하 2컷): 상단 단톡방 MT 공지. 삐야기 '야, 우리 MT 간대!' 친구 A '와 드디어.' 친구 B '선배들이랑도 친해지는 거 아니냐?' 기대 가득 / 하단 출발 전날 짐 싸는 삐야기. 엄마 '며칠 가는데?' 삐야기 '하루.' 엄마 '이사 가니?'",
            "3p(상·하 2컷): 상단 버스 뒷자리 간식·노래. 친구 A '도착하면 뭐부터 하지?' 삐야기 '일단 놀아야지.' 친구 B '뭘 놀 건데?' 삐야기 '몰라.' / 하단 숙소 조 편성 찢어짐. 삐야기 '야, 우리 찢어졌어.' 낯선 선배·동기 사이 어색하게 선 삐야기",
            "4p(상·하 2컷): 상단 조별 몸으로 말해요 게임! 선배 '제시어는 펭귄!' 짧은 날개 붙이고 뒤뚱대는 삐야기. 동기 '닭!' 삐야기 '…….' 전원 폭소하며 어색함 해소 / 하단 저녁 바비큐. 친구 A '이거 다 탄 거 아니야?' 삐야기 '이 정도면 괜찮아.' 친구 B '고기 아니고 숯을 먹을 건데?'",
            "5p(상·하 2컷): 상단 깊어가는 밤 선배와 대화. 선배 '너희 지금을 즐겨라.' 삐야기 '선배도 2학년 아니에요??' 선배 '1년마다 숨이 달라져 조심해라 금방이다.' 폭소 / 하단 다 잠든 밤 이불 속 수다. 친구 A '다음 방학에 우리끼리 여행 갈까?' 삐야기 '바다 어때?' 친구 B '좋다.'",
            "6p(엔딩): 돌아오는 버스 안 서로 기대 잠든 친구들과 폰 속 MT 사진 넘겨보는 삐야기. 하단 나레이션 박스: '출발할 때는 어색했던 사람들이, 돌아오는 길에는 다음 약속을 잡는 사람들이 되어 있었다.'",
        ],
        "commentQuestion": "대학교 MT에서 제일 기억에 남는 에피소드 있으세요?",
    },
    5: {
        "episode": 5,
        "code": "EP.05",
        "chapter": "CHAPTER 01. 나는 어른이 되었다",
        "title": "대학 축제",
        "outfit": "outing_casual",
        "pages": [
            "1p(표지): 상단 '청춘일기', 축제 무대 응원봉 들고 친구들과 신나게 뛰는 삐야기, 하단 'EP.05 대학 축제'",
            "2p(상·하 2컷): 상단 축제 포스터 발견! 삐야기 '야!! 축제 라인업 떴어!' 친구 A '무조건 가야지.' 친구 B '그날 약속 잡지 마.' / 하단 축제 당일. 친구 A '뭐부터 할까?' 삐야기 '먹을 거!' 친구 B '아까 밥 먹었는데?' 삐야기 '축제잖아.'",
            "3p(상·하 2컷): 상단 떡볶이·닭꼬치·음료 플렉스. 친구 A '생각보다 비싸다.' 삐야기 '축제니까 괜찮아.' 친구 B '너 오늘 부자야?' 삐야기 '오늘만.' / 하단 무대 앞 대기. 친구 A '다리 아프다.' 친구 B '조금만 참아.' 삐야기 '우리 몇 시간째 서 있지?' 그래도 신남",
            "4p(상·하 2컷): 상단 무대 시작! 대사 최소화, 두 팔 들고 친구들과 노래 부르며 뛰노는 삐야기의 환한 표정 / 하단 공연 후 단체 사진. 친구 A '하나 둘 셋!' (찰칵) 삐야기만 눈 감음 '다시.' 두 번째엔 친구 B 눈 감음. 친구 A '그냥 써.'",
            "5p(상·하 2컷): 상단 마지막 공연 종료. 삐야기 '벌써 끝났어?' 친구 A '뭐 먹으러 갈까?' 친구 B '아직 놀아야지.' 환해지는 삐야기 / 하단 학교 앞 늦은 저녁, 목 쉰 삐야기. 친구 A '목소리 왜 그래?' 삐야기 '나 오늘 좀 열심히 살았어.' 친구 B '노는 걸?' 폭소",
            "6p(엔딩): 집에 가는 길 폰에 가득한 사진과 단톡방 메시지. 친구 A '내년에도 같이 가자.' 삐야기 '당연하지.' 하단 나레이션 박스: '다음 해에도 당연히 함께할 거라고 생각했다. 그때는 우리에게 남은 시간이 아주 많았다.'",
        ],
        "commentQuestion": "가장 기억에 남았던 대학 축제 가수나 무대 있으신가요?",
    },
    6: {
        "episode": 6,
        "code": "EP.06",
        "chapter": "CHAPTER 01. 나는 어른이 되었다",
        "title": "돌계단",
        "outfit": "campus_daily",
        "pages": [
            "1p(표지): 상단 '청춘일기', 저녁 하늘 아래 학교 돌계단에 나란히 앉아 치킨과 음료·맥주를 먹는 삐야기와 친구들, 하단 'EP.06 돌계단'",
            "2p(상·하 2컷): 상단 수업 끝난 오후 기분 좋은 바람. 삐야기 '와, 오늘 날씨 진짜 좋다.' 친구 B '집에 가기 좀 아까운데?' / 하단 즉흥 약속. 친구 B '돌계단에서 치맥?' 삐야기 '오.' 친구 A '좋은데?' 계획 없이 정해진 자리",
            "3p(상·하 2컷): 상단 돌계단 위 치킨 상자 오픈. 친구 B '닭다리는 내 거다.' 삐야기 '늦었어.' (이미 닭다리 무는 중) 친구 B '아 진짜.' / 하단 별것 아닌 수다. 친구 A '오늘 교수님이 질문한 거 봤냐?' 삐야기 '자는 줄 알고 찔린 거잖아.' 친구 B '자는 줄 안 게 아니라 잤잖아.' 삐야기 '…….' 폭소",
            "4p(상·하 2컷): 상단 방학 상상. 친구 B '방학 때 어디 갈까?' 친구 A '바다? 돈은 있고?' 삐야기 '그건 그때의 내가 알아서 하겠지.' / 하단 문득 고개를 들어 넓고 여유로운 하늘과 구름을 바라보는 삐야기. 나레이션 '그러다 문득 하늘을 바라봤다.'",
            "5p(단일 감성 컷): 돌계단에 나란히 앉은 세 친구의 뒷모습과 치킨 상자. 친구 A '야, 뭐 봐?' 삐야기 '그냥. 하늘 예쁘다.' 함께 하늘을 올려다보는 셋. 나레이션 '어디에 가야 하는 것도 아니었고, 꼭 무언가를 해야 하는 것도 아니었다. 세상은 이렇게 여유롭고 행복하기도 한 곳이구나.'",
            "6p(엔딩): 해가 저물고 치킨 상자를 정리하며 돌계단을 내려가는 셋. 친구 B '다음에 또 먹자.' 삐야기 '좋지.' 하단 나레이션 박스: '그날 특별한 일이 있었던 건 아니었다. 그냥 친구들과 치킨을 먹고 하늘을 바라봤을 뿐이었다. 그런데 이상하게도 오래 기억에 남았다.'",
        ],
        "commentQuestion": "별일 없었는데도 유독 오래 기억에 남는 친구들과의 순간이 있나요?",
    },
    7: {
        "episode": 7,
        "code": "EP.07",
        "chapter": "CHAPTER 01. 나는 어른이 되었다",
        "title": "돈이 어디 갔지?",
        "outfit": "campus_daily",
        "pages": [
            "1p(표지): 상단 '청춘일기', 스마트폰 통장 잔액 화면을 보고 얼어붙은 삐야기, 하단 'EP.07 돈이 어디 갔지?'",
            "2p(상·하 2컷): 상단 수업 끝나고 친구 A '오늘 고기?' 삐야기 '가자!' / 하단 계산대. 삐야기 '내가 먼저 결제할게. 보내줘.' (잔액 부족 삑!) 삐야기 '……?' 직원 '다른 카드 있으세요?' 친구가 대신 결제",
            "3p(상·하 2컷): 상단 집에서 통장 내역 확인(학식·카페·술집·택시·노래방·치킨 줄줄이). 삐야기 '누가 내 돈 다 쓴 거야?' 다시 보더니 '나네.' / 하단 엄마 전화. 엄마 '용돈은 충분해?' 삐야기 '응 충분해! 나도 이제 어른인데 뭘.' 전화 끊고 '어른이 굶게 생겼는데.'",
            "4p(상·하 2컷): 상단 단톡방 긴급 절약 선언. 삐야기 '얘들아 나 돈 없어. 당분간 절약한다.' 친구 A '나도 없음.' 친구 B '나도.' 친구 A '그럼 오늘 학식?' / 하단 학식 먹으며 친구 B '돈 없어도 놀 수 있지. 공원 산책?' 삐야기 '우리 대학생 맞지?'",
            "5p(상·하 2컷): 상단 공원 벤치 무료 데이트(지나가는 강아지 구경). 친구 A '생각보다 괜찮은데?' 잠시 후 친구 B '근데 배고프다.' 서로 쳐다봄 / 하단 여름방학 바다 여행 얘기. 삐야기 '우리 돈 없잖아.' 친구 A '방학 때 알바하면 되지.' 고민하는 삐야기",
            "6p(엔딩): 침대에 누워 알바 공고를 찾아 저장하는 삐야기 '하… 바다는 가고 싶고, 돈은 벌어야겠고.' 하단 나레이션 박스: '하고 싶은 것이 많아졌다. 그런데 하고 싶은 일을 하려면 생각보다 많은 것이 필요했다.'",
        ],
        "commentQuestion": "스무 살 때 제일 돈 많이 썼던 곳은 어디였어요? (1. 식비/술값 vs 2. 옷/쇼핑)",
    },
    8: {
        "episode": 8,
        "code": "EP.08",
        "chapter": "CHAPTER 01. 나는 어른이 되었다",
        "title": "우리 공부하러 온 거 맞지?",
        "outfit": "campus_daily",
        "pages": [
            "1p(표지): 상단 '청춘일기', 책과 노트북을 잔뜩 펼쳐놓고 친구들과 야식을 먹고 있는 삐야기, 하단 'EP.08 우리 공부하러 온 거 맞지?'",
            "2p(상·하 2컷): 상단 강의실 교수님 '다음 주부터 기말고사입니다.' 삐야기 속마음 '벌써?' 친구 A와 불안한 눈빛 교환 / 하단 시험 범위 확인. 친구 A '여기 이해했어?' 삐야기 '여기까지 배웠어? 우리 같은 수업 들은 거 맞지?'",
            "3p(상·하 2컷): 상단 도서관 집결. 삐야기 '오늘 집에 안 간다.' 친구 B '진짜 각 잡고 하자.' 노트북 펼치자마자 친구 B '밥부터 먹을까?' / 하단 밥 먹고 '졸리니까 커피 사 올까?' 카페 수다 떨고 도서관 돌아오니 이미 저녁. 친구 B '우리 몇 시간 공부했지?' 삐야기 '준비는 많이 했는데.'",
            "4p(상·하 2컷): 상단 깊어진 새벽, 드디어 진지하게 서로 문제 알려주며 밤샘 공부하는 셋. 친구 A '이건 이렇게 푸는 거래.' 삐야기 '오… 이해했다.' / 하단 시험 당일 시험지 첫 문제·두 번째 문제 정적. 삐야기 속마음 '내가 공부한 부분은 어디 갔지?'",
            "5p(상·하 2컷): 상단 시험 끝! 친구 A '어땠냐?' 삐야기 '묻지 마.' 친구 B '그래도 끝났다.' 친구 A '오늘 놀자.' 환하게 웃는 셋 / 하단 성적 발표 화면 말없이 바라보는 삐야기. 단톡방 친구 A '성적 봤냐?' 친구 B '다음 학기엔 진짜 열심히 한다.' 삐야기 '나도.'",
            "6p(엔딩 — CHAPTER 01 END): 방학을 앞두고 조용해진 캠퍼스 돌계단을 걸으며 폰에 저장된 여름방학 알바 공고를 보는 삐야기. 하단 나레이션 박스: '처음이라 서툰 것도 많았다. 그래도 즐거웠던 순간들을 후회하고 싶지는 않았다. 그때의 나는, 대학생이 된 것이 참 좋았다. (CHAPTER 01 END · 다음 화: 첫 알바 시작!)'",
        ],
        "commentQuestion": "시험 기간 도서관 가면 제일 먼저 하는 일은? (1. 밥/커피부터 vs 2. 자리 정리부터)",
    },
}


def extract_episode_number(text: str) -> int | None:
    if not text:
        return None
    m = re.search(r"EP\.?\s*0*(\d{1,3})", text, flags=re.IGNORECASE)
    if m:
        return int(m.group(1))
    m2 = re.search(r"청춘일기[^\n]{0,12}?0*(\d{1,3})\s*화", text)
    if m2:
        return int(m2.group(1))
    return None


def _episode_payload(ep_num: int, completed: set[int]) -> dict:
    code = f"EP.{ep_num:02d}"
    if ep_num in CHAPTER_01_EPISODES:
        ep_data = CHAPTER_01_EPISODES[ep_num]
        return {
            "mode": "scripted_chapter_1",
            "episodeNumber": ep_num,
            "episodeCode": code,
            "completedEpisodes": sorted(completed),
            "chapter": ep_data["chapter"],
            "fullTitle": f"《청춘일기》 {code} {ep_data['title']}",
            "recommendedOutfit": ep_data["outfit"],
            "pageCount": len(ep_data["pages"]),
            "pages": ep_data["pages"],
            "commentQuestion": ep_data["commentQuestion"],
            "seriesBible": SERIES_BIBLE,
            "rules": [
                "반드시 위 6페이지 대본의 대사·장면·나레이션을 빠짐없이 살려 세로형(4:5) 낱장 이미지 총 6장을 생성한다.",
                "대본·이미지·캡션 어디에도 'AI 일러스트', 'AI 생성', 'AI 제작' 등 AI 관련 표현을 절대 넣지 않는다.",
                "생성 완료 즉시 save_studio_image_draft(account='yagi_bbi', auto_publish=true, also_save_reel=true, reel_delay_minutes=20)로 피드 즉시 게시 + 20분 뒤 릴스 자동 게시를 등록한다.",
            ],
        }

    if ep_num in EXTENDED_CHAPTER_BEATS:
        info = EXTENDED_CHAPTER_BEATS[ep_num]
        return {
            "mode": "planned_saga_continuation",
            "episodeNumber": ep_num,
            "episodeCode": code,
            "completedEpisodes": sorted(completed),
            "chapter": info["chapter"],
            "fullTitle": f"《청춘일기》 {code} {info['title']}",
            "episodeBeat": info["beat"],
            "recommendedOutfit": info["outfit"],
            "pageCount": 6,
            "seriesBible": SERIES_BIBLE,
            "rules": [
                f"위 줄거리({info['beat']})를 바탕으로 이전 회차(EP.{ep_num - 1:02d})와 자연스럽게 이어지는 {code} 6페이지 대본(1p 표지 + 2~5p 상·하 2컷 전개 + 6p 여운 엔딩 + 댓글 질문)을 작성하고 세로형(4:5) 낱장 이미지 6장을 생성한다.",
                "주인공 삐야기, 친구 A·친구 B, 엄마의 기존 성격·말투·순백 미니멀 낙서체 그림체를 100% 유지한다.",
                "대본·이미지·캡션 어디에도 AI 관련 표현을 절대 넣지 않는다.",
                "생성 완료 즉시 save_studio_image_draft(account='yagi_bbi', auto_publish=true, also_save_reel=true, reel_delay_minutes=20)로 피드 즉시 게시 + 20분 뒤 릴스 자동 게시를 등록한다.",
            ],
        }

    season2_themes = (
        ("office_rookie", "직장인 월급날·점심시간·칼퇴·연차·월요병 현실 공감"),
        ("home_lazy", "5평 자취생의 생활 절약·장보기·주말 휴식·집콕 현실 공감"),
        ("outing_casual", "친구 A·B와의 주말 약속·소비 공감·소소한 행복"),
        ("office_rookie", "사회초년생의 재테크·통장 관리·충동구매 반성 공감"),
    )
    outfit_s2, theme_s2 = season2_themes[(ep_num - 41) % len(season2_themes)]
    return {
        "mode": "season_2_infinite_daily",
        "episodeNumber": ep_num,
        "episodeCode": code,
        "completedEpisodes": sorted(completed),
        "chapter": "SEASON 2. 어른 삐야기의 현실 생존 일상",
        "fullTitle": f"《청춘일기 시즌2》 {code}",
        "episodeBeat": (
            f"시즌 1(EP.01~40, 대학 입학→알바→자취→취업)을 마치고 사회초년생 자취생이 된 삐야기의 새로운 공감 에피소드. "
            f"이번 화 추천 테마: {theme_s2}. get_korean_trends()와 최근 게시물 목록을 참고해 계절감·시사 트렌드를 자연스럽게 녹이고 중복을 피하라."
        ),
        "recommendedOutfit": outfit_s2,
        "pageCount": 6,
        "seriesBible": SERIES_BIBLE,
        "rules": [
            f"시즌 2 {code}를 6페이지(1p 공감 후킹 표지 + 2~5p 상·하 2컷 현실 공감·반전 + 6p '1번 vs 2번' 댓글 참여 질문 컷)로 기획하고 세로형(4:5) 낱장 이미지 6장을 생성한다.",
            "사회초년생 삐야기, 친구 A·친구 B, 엄마의 기존 캐릭터성과 순백 미니멀 낙서체 그림체를 100% 유지한다.",
            "대본·이미지·캡션 어디에도 AI 관련 표현을 절대 넣지 않는다.",
            "생성 완료 즉시 save_studio_image_draft(account='yagi_bbi', auto_publish=true, also_save_reel=true, reel_delay_minutes=20)로 피드 즉시 게시 + 20분 뒤 릴스 자동 게시를 등록한다.",
        ],
    }


def _scan_series_progress(recent_posts: list[dict]) -> tuple[set[int], set[int]]:
    completed: set[int] = set()
    pending: set[int] = set()
    for post in recent_posts:
        if post.get("format") == "REEL":
            continue
        title = str(post.get("title") or "")
        caption_preview = str(post.get("captionPreview") or post.get("caption") or "")
        combined = f"{title}\n{caption_preview}"
        if "청춘일기" not in combined:
            continue
        ep = extract_episode_number(title) or extract_episode_number(caption_preview)
        if not ep or post.get("state") in {"FAILED", "CANCELLED", "WORK_DRAFT"}:
            continue
        if post.get("state") in {"PUBLISHED", "COMPLETE"} and post.get("publishedAt"):
            completed.add(ep)
        else:
            pending.add(ep)
    return completed, pending


def get_next_episode(recent_posts: list[dict]) -> dict:
    # Use Studio publication receipts (both PUBLISHED and 7-day COMPLETE states count as finished).
    completed, pending = _scan_series_progress(recent_posts)
    if pending - completed:
        raise ValueError("이전 청춘일기 피드가 발행 중이거나 결과 미확인 상태입니다. 재게시하지 마세요.")
    if not completed:
        raise ValueError("기존 청춘일기 발행 이력을 확인할 수 없습니다. 회차를 임의로 선택하지 마세요.")
    return _episode_payload(max(completed) + 1, completed)


def preview_upcoming_episodes(recent_posts: list[dict] | None = None, count: int = 3) -> list[dict]:
    completed, pending = _scan_series_progress(recent_posts or [])
    start_ep = (max(completed) + 1) if completed else 1
    in_flight = sorted(pending - completed)
    cards: list[dict] = []
    for offset in range(max(1, min(7, count))):
        ep_num = start_ep + offset
        data = _episode_payload(ep_num, completed)
        summary = (
            data["pages"][1]
            if data.get("pages") and len(data["pages"]) > 1
            else str(data.get("episodeBeat") or "")
        )
        cards.append({
            "id": f"ep-{ep_num:02d}",
            "slot": offset + 1,
            "episodeCode": data["episodeCode"],
            "hookTitle": data["fullTitle"],
            "category": data["chapter"].split(".")[0].strip(),
            "scriptOutline": summary,
            "recommendedOutfit": data["recommendedOutfit"],
            "status": "IN_FLIGHT" if ep_num in in_flight else "SCHEDULED_SERIAL",
            "requiresLink": False,
        })
    return cards
