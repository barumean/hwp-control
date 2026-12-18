# hwp-control

한컴 한글 HWP/HWPX 문서를 AI 코딩 에이전트(Codex CLI, Claude Code 등)가 안전하게 제어·검증하기 위한 스킬입니다.

- **하이브리드 접근**: Windows COM 자동화(한글 엔진 직접 제어) + 한글 없이 HWPX XML 직접 편집
- **자체 완결형**: 폴더 하나만 복사하면 어느 머신·어느 작업 디렉터리에서든 동작 (외부 저장소 의존 없음)
- **검증 우선**: 모든 편집은 저장본을 다시 열어 확인하기 전까지 성공으로 간주하지 않음
- **번들 스크립트**: 위치가 붙은 텍스트 추출(표 칸·캡션·머리말 구분, 강제 줄바꿈·쪽 나눔 표시), 셀별 텍스트/병합 형상 비교, 한 칸·한 군데 치환, 빈 칸 채우기, 표 너비, 문단 지우기·옮기기·넣기·합치기, 표의 행·열·여백, 캡션 번호 점검(검증 내장), 한글(COM) 실행으로 형식 변환·전체 치환·여러 건 일괄 치환·양식 채우기·쪽 배치 비교·쪽 이미지(검증 내장)

## 요구 사항

| 작업 경로 | 필요한 것 |
|---|---|
| COM 제어 (한글을 띄워 편집·서식·표 구조) | Windows + 한컴 한글(2010~2022, NEO) + `pip install pyhwpx` (`pywin32` 자동 설치) |
| HWPX 편집·검증 (한글 불필요) | Python 3.9+ — 표준 라이브러리만 사용 |
| HWP 텍스트 추출 (한글 불필요) | Python 3.9+ + `pip install olefile` |

실측 검증 환경: Hancom Office NEO 9.6.1 / pyhwpx 1.7.2. 다른 버전에서는 `hasattr`로 API 존재를 먼저 확인하고 저장 결과 검증으로 판정하세요. 버전별 호환성은 [SKILL.md](SKILL.md)의 Version compatibility 참고.

`scripts/hwp_com.py`는 Windows 11 / 한글 9.6.1에서 `selftest` 42단계를 모두 통과했습니다(1.1.0, 실행 기록은 [CHANGELOG.md](CHANGELOG.md)의 Status). 1.0.0의 26단계와 1.1.0에서 더한 16단계가 모두 들어 있습니다. 확인한 것은 다음과 같습니다.

- 한글 실행·보안 모듈 등록·종료, `info`(`--structure`·`--breaks`·`--find` 포함)
- `convert`: HWP→HWPX, HWP→PDF, HWPX→HWP, 여러 파일 한 번에(`--outdir`), PDF 일부 쪽만(`--pages`)
- `replace`: 문서 전체(HWP·HWPX), 여러 건 일괄(`--pairs`, 횟수를 적은 목록 포함), 한 군데(`--nth`), 칸 지정(`--anchor`)
- `fill`: 누름틀, 이름·주소로 빈 칸, 누름틀과 빈 칸 함께
- `.hwp`에서 `width`, `insert-after`, `insert-before`, `join`, `page-break`(`--in-place`), `move-range`, `delete-range`, `set-cell`, `delete-row`, `col-width`, `cell-margin`, `renumber`
- `pages`(`--range`·`--tsv` 포함), `layout-diff`(처음 달라진 쪽 표시 포함), `render`(쪽 이미지 한 장)
- `--expect-pages`(쪽수가 맞으면 통과, 다르면 실패), `--done-file`
- `rebuild`, 그리고 `hwpx_edit.py`로 고친 파일(셀 치환, 표 너비, 빈 칸 채우기)을 한글이 다시 여는 것

샘플은 작게 만든 문서(문단 하나, 3×3 표, 작은 그림 두 개, 누름틀 하나)라서 실제 문서에서는 다루지 못한 경우가 나올 수 있습니다. 다음은 실제 한글에서 아직 확인하지 않았습니다.

- 제한 시간을 넘겼을 때의 처리(종료 코드 3), `--kill-stale`
- `--skip-missing`, `join --line-breaks`, `page-break --off`, `numbering`, `--log`, `layout-diff --render-changed`
- 캡션이 있는 문서의 `renumber`(샘플에는 캡션이 없습니다)
- 구역이 여러 개이거나 머리말·캡션이 있는 문서, 큰 파일

실제 문서를 고친 뒤에는 결과 파일을 한글에서 열어 모양을 확인하세요.

처음 쓰는 컴퓨터나 다른 한글 버전에서는 아래 두 명령으로 먼저 확인하세요.

```
python scripts/hwp_com.py probe --launch    # 한글 실행·보안 모듈 등록·종료
python scripts/hwp_com.py selftest          # 샘플 문서를 만들어 모든 명령을 실행, 단계별 PASS/FAIL 출력
```

`selftest`는 임시 폴더에 샘플 문서(문단, 3×3 표, 작은 그림 두 개, 누름틀)를 만들고 42단계를 실행합니다. 변환·치환·누름틀 채우기·빈 칸 채우기, 한글 없는 HWPX 편집 결과를 한글이 다시 여는지, 일괄 치환·한 군데 치환·문단 명령·표의 행·열·여백 명령, 쪽 배치 비교, 쪽 이미지, 쪽수 확인(`--expect-pages`)까지 봅니다. 모두 통과하면 `SELFTEST: 42/42 passed`가 나옵니다. 사용자 문서는 건드리지 않고, 실패하면 임시 폴더를 남겨 경로를 알려줍니다.

## 사용법

### 1. 준비

1. 스킬 폴더(`hwp-control`)를 에이전트의 스킬 위치에 넣어 둡니다.
2. 편집할 문서가 있는 폴더에서 에이전트(`claude` 또는 `codex`)를 실행합니다.
3. 한글을 띄워서 하는 작업(서식, 양식 채우기, `.hwp` 편집)이 필요하면 Windows에 한글과 `pyhwpx`를 설치해 둡니다. HWPX 표 편집과 텍스트 추출만 할 때는 Python만 있으면 됩니다.

### 2. 지시하는 법

평소 말하듯 요청하면 스킬이 자동으로 붙습니다. 붙지 않으면 "hwp-control 스킬로 …"처럼 이름을 넣어 말하거나, Claude Code에서는 `/hwp-control`로 직접 부릅니다.

지시에는 네 가지를 넣으세요: **어느 파일**, **어느 위치**, **무엇을 어떻게**, **무엇이 그대로여야 하는지**.

| 이렇게 하면 헤맵니다 | 이렇게 하세요 |
|---|---|
| "이 문서 표 좀 고쳐줘" | "`보고서.hwpx`의 첫 번째 표 너비를 150mm로 맞춰줘. 셀 내용과 병합은 그대로여야 해" |
| "Draft를 Final로 바꿔줘" | "`보고서.hwpx` 첫 번째 표의 '검토 상태' 옆 칸에 있는 Draft만 Final로 바꿔줘. 본문의 Draft는 건드리지 마" |
| "신청서 채워줘" | "`신청서.hwp`에서 '성명' 오른쪽 칸에 홍길동, '소속' 오른쪽 칸에 총무팀을 넣고 `신청서_작성.hwp`로 저장해줘" |
| "(단위 : %)를 (단위 : 일)로 바꿔줘" | "`보고서.hwp`에서 '카. 현상일수' 다음에 처음 나오는 (단위 : %)만 (단위 : 일)로 바꿔줘" |
| "기온 부분 지워줘" | "`보고서.hwp`에서 '가. 기온' 문단부터 '나. 강수량' 바로 앞까지 지워줘. 쪽수가 달라지면 알려줘" |

결과는 항상 새 파일(기본 `<원본>_edited.<확장자>`)로 저장되고 원본은 바뀌지 않습니다.

### 3. 예시

**문서 내용 파악하기** (한글 불필요)

> `보고서.hwpx` 내용을 읽고 표가 몇 개인지, 각각 크기가 얼마인지 알려줘

에이전트는 아래 명령을 실행하고 결과를 요약해 줍니다.

```
python scripts/hwpx_check.py text   보고서.hwpx
python scripts/hwpx_check.py tables 보고서.hwpx --brief
```

```
table 0: Contents/section0.xml 3x2 width=41950HU (148.0mm) cells=5
table 1: Contents/section0.xml 1x1 width=9000HU (31.8mm) cells=1
```

`text`는 문단마다 한 줄씩 출력합니다(표 셀의 문단 포함). 채우지 않은 누름틀의 안내문은 문서 내용이 아니므로 출력하지 않습니다. 표 번호는 0부터 세고, 표 안의 표는 별도 번호를 받습니다.

**어디에 있는 글인지 함께 보기** (한글 불필요)

> `보고서.hwpx`에서 "(단위 : %)"가 어디어디에 있는지, 강제로 쪽을 나눈 곳이 어디인지 알려줘

```
python scripts/hwpx_check.py text   보고서.hwpx --structure
python scripts/hwpx_check.py find   보고서.hwpx "(단위 : %)"
python scripts/hwpx_check.py breaks 보고서.hwpx
python scripts/hwp_text.py 보고서.hwp --structure
```

```
[@3] 기온 본문 (단위 : %) 첫째
[@4 page-break] 나. 강수량
[@5] 강수량 본문⏎둘째 줄 (단위 : %)
[@6 caption table 0] 표 7. 지점별 값 (단위 : %)
[@6 table 0 (1,0)] 궁평항
[@6 table 0 (1,1)] 63,522
```

```
0: [@3] '기온 본문 (단위 : %) 첫째'
1: [@5] '강수량 본문\n둘째 줄 (단위 : %)'
2: [@6 caption table 0] '표 . 지점별 값 (단위 : %)'
```

`--structure`는 문단 하나를 한 줄로 찍고 앞에 위치를 붙입니다. `@3`은 본문의 3번 문단(0부터), `table 0 (1,1)`은 0번 표의 2행 2열, 그 밖에 `caption`(캡션), `header`·`footer`(머리말·꼬리말), `footnote`·`endnote`(각주·미주), `textbox`(글상자)가 있습니다. 문단 안에서 줄만 바꾼 곳(Shift+Enter)은 `⏎`로, 강제로 쪽을 나눈 문단(Ctrl+Enter)은 `page-break`로 표시합니다. 위치 없이 `⏎` 표시만 필요하면 `--mark-breaks`를 씁니다. 스크립트 출력은 콘솔 설정(한글 Windows의 cp949 등)과 관계없이 항상 UTF-8이라서 `⏎`가 그대로 나옵니다. `python -X utf8`을 붙일 필요가 없습니다. `find`가 매긴 번호는 아래 "한 군데만 바꾸기"의 `--nth`에 그대로 씁니다.

**표의 한 칸만 고치기** (한글 불필요)

> `보고서.hwpx` 첫 번째 표 2행 2열의 Draft를 Final로 바꿔줘. 다른 칸과 본문은 그대로 둬

```
python scripts/hwpx_edit.py replace 보고서.hwpx --cell 0:1:1 Draft Final
```

```
OBJECTS same
OK replace table 0 cell (1,1): 'Draft' -> 'Final' (2 occurrence(s)); verified; saved …/보고서_edited.hwpx
```

`OBJECTS same`은 표·그림·수식 같은 개체 수가 그대로라는 뜻이고, `hwpx_edit.py`의 편집 명령마다 나옵니다. 문단을 지워 표가 함께 없어졌을 때처럼 편집에 따른 변화는 `OBJECTS tbl -1, … (expected)`로 알려주고, 뜻하지 않게 개체 수가 달라지면 검증 실패로 처리합니다. `--cell 표:행:열`은 모두 0부터 셉니다. 그 칸 안의 일치 항목을 모두 바꾸며, 글자 일부에만 서식이 걸려 단어가 나뉘어 저장된 경우도 찾습니다. 찾는 글자 사이에 탭·줄바꿈·누름틀 경계가 끼어 있으면 바꾸지 않고 오류(종료 코드 2)를 냅니다.

칸 번호 대신 옆 칸의 글자로 가리킬 수도 있습니다. 아래는 내용이 `궁평항`인 칸의 오른쪽 칸에서 바꿉니다.

```
python scripts/hwpx_edit.py replace 보고서.hwpx 63,522 64,000 --anchor 궁평항 --move right
```

**같은 글자 중 한 군데만 바꾸기** (한글 불필요)

> `보고서.hwpx`에서 '나. 강수량' 다음에 처음 나오는 "(단위 : %)"만 "(단위 : mm)"로 바꿔줘

```
python scripts/hwpx_edit.py replace 보고서.hwpx "(단위 : %)" "(단위 : mm)" --after "나. 강수량"
python scripts/hwpx_edit.py replace 보고서.hwpx "(단위 : %)" "(단위 : mm)" --nth 1
```

```
OBJECTS same
OK replace occurrence 1 of '(단위 : %)' -> '(단위 : mm)' at [@5]; verified; saved …/보고서_edited.hwpx
```

`--after 기준문구`는 기준 문구 뒤에 처음 나오는 것 하나를, `--nth N`은 `find`가 매긴 N번째(0부터) 하나를 바꿉니다. 기준 문구는 문서에 한 번만 나와야 합니다.

**문단 지우기·옮기기·넣기·합치기** (한글 불필요)

> `보고서.hwpx`에서 '가. 기온'부터 '나. 강수량' 앞까지 지워줘

```
python scripts/hwpx_edit.py delete-range 보고서.hwpx "가. 기온" "나. 강수량"
python scripts/hwpx_edit.py move-range   보고서.hwpx "나. 강수량" "다. 기압" --before "가. 기온"
python scripts/hwpx_edit.py insert-after 보고서.hwpx "다. 기압" "새로 넣는 문단"
python scripts/hwpx_edit.py join         보고서.hwpx "강수량 본문" --line-breaks --sep " "
python scripts/hwpx_edit.py page-break   보고서.hwpx "나. 강수량" --off
```

```
NOTE: paragraph @4 '나. 강수량' carries a forced page break; the break moved with it
OBJECTS same
OK move 3 paragraph(s) @4 '나. 강수량' .. @6 '' before @2 '가. 기온'; verified; saved …/보고서_edited.hwpx
```

- 문단은 `@번호`(`--structure`에 나온 번호)나 문단이 시작하는 글자로 가리킵니다. 글자로 가리킬 때는 그렇게 시작하는 문단이 하나뿐이어야 하고, 여럿이면 `글자{{번호}}`로 고릅니다.
- `delete-range 시작 끝`은 시작 문단부터 끝 문단 **바로 앞**까지 지웁니다. 끝 문단까지 지우려면 `--inclusive`, 문단 하나만 지우려면 시작만 줍니다. `move-range`도 같은 방식으로 범위를 잡습니다.
- `insert-after`는 기준 문단과 같은 모양의 문단을 그 뒤에 넣습니다. `join`은 다음 문단을 끌어와 합치고, `--line-breaks`를 붙이면 문단 안의 강제 줄바꿈(Shift+Enter)을 없앱니다.
- 강제 쪽 나눔(Ctrl+Enter)은 새 쪽이 시작되는 문단에 붙어 있습니다. 그 문단을 옮기면 같이 가고 지우면 같이 없어지며, 그럴 때마다 `NOTE:` 줄로 알려줍니다. `page-break 문단 --on|--off`로 따로 넣거나 뺄 수 있습니다.
- 표 안의 문단은 다루지 않습니다. 구역의 첫 문단(쪽 설정이 들어 있음)은 지우거나 옮길 수 없습니다.

**표 너비 맞추기** (한글 불필요)

> `보고서.hwpx` 첫 번째 표를 100mm로 줄여줘

```
python scripts/hwpx_edit.py width 보고서.hwpx --table 0 --mm 100
```

```
OBJECTS same
OK width table 0: 41950 -> 28346 HU; verified; saved …/보고서_edited.hwpx
```

열 너비를 같은 비율로 줄이고, 저장본을 다시 열어 너비·병합·셀 내용이 맞는지 확인한 뒤에만 결과 파일을 만듭니다.

**HWP에서 글만 뽑기** (한글 불필요, `olefile` 필요)

> `공고문.hwp`의 본문을 `공고문.txt`로 뽑아줘

```
python scripts/hwp_text.py 공고문.hwp --out 공고문.txt
```

**문서 전체에서 글자 바꾸기** (Windows + 한글 필요)

> `보고서.hwp`에서 "2025년"을 전부 "2026년"으로 바꿔줘

```
python scripts/hwp_com.py replace 보고서.hwp 2025년 2026년
```

```
OK replace '2025년' -> '2026년' (6 occurrence(s)); verified; saved …/보고서_edited.hwp
RESULT OK replace exit=0 pages=36 out=…/보고서_edited.hwp
```

한글을 보이지 않게 따로 실행해 바꾼 뒤, 저장본을 다시 열어 바뀐 곳 외에는 글과 표 구조가 그대로인지 확인합니다. `hwp_com.py`는 명령마다 맨 끝에 `RESULT` 줄(성공 여부, 종료 코드, 쪽수, 결과 경로)을 출력하고, 진행 상황은 `PROGRESS` 줄로 따로(stderr) 알려줍니다. 쪽수가 달라지면 `NOTE:` 줄로 알려주고, `--expect-pages same`을 붙이면 쪽수가 달라졌을 때 저장하지 않고 실패로 끝냅니다. 본문뿐 아니라 표, 캡션, 머리말·꼬리말에 있는 것도 함께 바뀝니다.

**여러 건을 한 번에 바꾸기** (Windows + 한글 필요)

> `보고서.hwp`를 `고칠목록.tsv`대로 한 번에 고쳐줘

```
python scripts/hwp_com.py replace 보고서.hwp --pairs 고칠목록.tsv
```

```
6 x '2025년' -> '2026년'
1 x '총무과' -> '총무팀'
OK replace 2 pair(s), 7 occurrence(s); verified; saved …/보고서_edited.hwp
RESULT OK replace exit=0 pages=36 out=…/보고서_edited.hwp
```

`고칠목록.tsv`는 UTF-8로 저장한 글 파일이고, 한 줄에 `찾을 글자<Tab>바꿀 글자` 한 쌍을 씁니다. 위에서부터 차례로 적용하고, 한글은 한 번만 실행해 한 번만 검증합니다. 큰 문서는 열고 저장하는 데만 1~2분씩 걸리므로 여러 건이면 이 방식이 훨씬 빠릅니다. 목록에 문서에 없는 글자가 있으면 아무것도 저장하지 않고 어느 줄인지 알려줍니다. 없는 것은 건너뛰고 나머지만 적용하려면 `--skip-missing`을 붙입니다.

한 줄에 셋째 칸(바뀌어야 하는 횟수)이나 넷째 칸(범위: `all`, `cell 표:행:열`, `@문단번호`)을 더 적으면 `replace-batch` 방식으로 처리합니다. 횟수가 하나라도 다르면 어긋난 줄을 모두 알려주고 아무것도 저장하지 않습니다. `.hwpx`는 한글 없이 `hwpx_edit.py replace-batch`로 같은 목록을 씁니다.

**`.hwp`에서 한 군데만 바꾸기, 문단 지우기·옮기기** (Windows + 한글 필요)

> `보고서.hwp`에서 '63,522' 왼쪽 칸의 "궁평"을 "궁평항"으로 바꾸고, '가. 기온'부터 '나. 강수량' 앞까지는 지워줘

```
python scripts/hwp_com.py info 보고서.hwp --structure --breaks
python scripts/hwp_com.py replace 보고서.hwp 궁평 궁평항 --anchor 63,522 --move left --out 보고서_작업.hwp
python scripts/hwp_com.py delete-range 보고서_작업.hwp "가. 기온" "나. 강수량" --in-place
```

위의 `hwpx_edit.py` 명령(`replace`의 `--cell`·`--anchor`·`--nth`·`--after`, `width`, `delete-range`, `move-range`, `insert-after`, `join`, `page-break`)과 아래 "스크립트 직접 실행"에 있는 나머지 편집 명령(`insert-before`, `replace-batch`, `set-cell`, `delete-row`, `col-width`, `cell-margin`, `renumber`, `numbering`)은 `hwp_com.py`에서 같은 이름과 옵션으로 `.hwp`에도 씁니다. 한글이 HWPX 사본을 내보내고, 그 사본을 고친 뒤, 한글이 다시 열어 원하는 형식으로 저장합니다. 저장본을 한 번 더 읽어 고친 내용과 글·표·쪽 나눔이 맞는지 확인한 뒤에만 결과 파일을 만듭니다. `.hwp`의 문단 번호와 표 번호는 `info --structure`로 봅니다.

`--in-place`는 결과를 새 파일로 만들지 않고 그 파일 자체를 고칩니다. 원본이 아니라 작업용 사본(`보고서_작업.hwp`)에 여러 번 이어서 고칠 때만 쓰세요. 검증에 실패하면 사본은 그대로 남습니다.

**쪽 배치가 어떻게 달라졌는지 보기** (Windows + 한글 필요)

> `보고서.hwp`와 `보고서_작업.hwp`의 쪽 배치를 비교해줘. 거의 빈 쪽이 생겼는지도 봐줘

```
python scripts/hwp_com.py pages 보고서_작업.hwp
python scripts/hwp_com.py layout-diff 보고서.hwp 보고서_작업.hwp
```

출력은 아래와 같은 형식입니다(값은 예시).

```
pages: 36 -> 38
FIRST-DIVERGENCE page=12 before='카. 현상일수' after='마. 기압'
text: 2 change(s)
  - [@41] 삭제된 문단
  + [@52] 새로 넣은 문단
forced breaks: 2 change(s)
  - page break before @40 '카. 현상일수'
  + page break before @33 '마. 기압'
page starts: 26 change(s)
  page 12: '카. 현상일수' -> '마. 기압'
  …
NOTE: 보고서_작업.hwp: page 13 has few characters (212; the median page has 890); it starts '바. 바람'
```

`pages`는 쪽마다 본문 첫 줄(머리말·꼬리말과 쪽 번호는 건너뜀)과 글자 수를 보여줍니다. `layout-diff`는 두 파일의 쪽수, 첫 줄이 처음 달라지는 쪽(`FIRST-DIVERGENCE`), 달라진 문단, 생기거나 없어진 강제 쪽 나눔, 쪽마다 첫 줄이 달라진 곳을 보여주고, 글자가 유난히 적은 쪽을 `NOTE:`로 알려줍니다(그림만 있는 쪽도 걸리므로 참고용입니다). 쪽수가 달라졌다는 `NOTE:`가 나왔을 때 `FIRST-DIVERGENCE`에 나온 쪽부터 보면 원인을 찾기 쉽습니다. 그 쪽을 그림으로 보려면 `render`를 씁니다.

**누름틀이 있는 양식 채우기** (Windows + 한글 필요)

> `신청서.hwp`의 누름틀에 성명은 홍길동, 소속은 총무팀으로 채워줘

```
python scripts/hwp_com.py info 신청서.hwp
python scripts/hwp_com.py fill 신청서.hwp 성명=홍길동 소속=총무팀
```

`info`는 쪽수, 표 목록, 누름틀 이름과 현재 값을 보여줍니다. `성명=홍길동`은 이름이 `성명`인 누름틀을 모두 채우고, `성명{{1}}=홍길동`처럼 쓰면 두 번째 것만 채웁니다.

**형식 바꾸기** (Windows + 한글 필요)

> `보고서.hwp`를 PDF로도 만들어줘

```
python scripts/hwp_com.py convert 보고서.hwp --out 보고서.pdf
python scripts/hwp_com.py convert 보고서.hwp --out 보고서.hwpx
```

**누름틀이 없는 양식 채우기** (`.hwpx`는 한글 불필요, `.hwp`는 Windows + 한글 필요)

> `신청서.hwpx`에서 '성명' 오른쪽 칸에 홍길동, '소속' 오른쪽 칸에 총무팀을 넣어줘

```
python scripts/hwpx_check.py tables 신청서.hwpx --cells
python scripts/hwpx_edit.py fill 신청서.hwpx 성명=홍길동 소속=총무팀
```

```
table 0 (0,0) '성  명'
table 0 (0,1) ''
table 0 (1,0) '소속'
table 0 (1,1) ''
```

```
OBJECTS same
OK fill table 0 cell (0,1) [성명] = '홍길동', table 0 cell (1,1) [소속] = '총무팀'; verified; saved …/신청서_edited.hwpx
```

`tables --cells`는 모든 표의 칸을 `표 (행,열) '내용'` 형식으로 보여줍니다. `성명=홍길동`은 내용 전체가 `성명`인 칸을 찾아(띄어쓰기는 무시하므로 `성  명`도 찾습니다) 그 오른쪽 칸에 값을 넣습니다. 병합된 칸도 처리합니다.

- 아래 칸에 넣기: `--below 비고=없음`
- 칸을 직접 지정하기: `--cell 0:1:1=총무팀` (표:행:열, 0부터)
- 같은 이름의 칸이 여러 개일 때: 명령이 멈추고 위치를 알려줍니다. `성명{{1}}=홍길동`처럼 몇 번째인지(0부터) 정하거나 `--cell`을 씁니다.
- 대상 칸에 이미 글자·그림·누름틀이 있으면 덮어쓰지 않고 멈춥니다(종료 코드 2). 있는 글자를 바꾸려면 `replace --cell`이나 `set-cell`을 씁니다.

`.hwp` 양식은 한글을 거칩니다. 명령은 누름틀 채우기와 같습니다.

```
python scripts/hwp_com.py info 신청서.hwp --cells
python scripts/hwp_com.py fill 신청서.hwp 성명=홍길동 소속=총무팀 --out 신청서_작성.hwp
```

`성명`이라는 누름틀이 있으면 누름틀을 채우고, 없으면 `성명` 칸의 오른쪽 칸을 채웁니다. 그래서 누름틀과 빈 칸이 섞인 양식도 한 번에 채울 수 있습니다. 칸은 한글이 내보낸 HWPX 사본에 써넣고, 한글이 그 사본을 다시 열어 원하는 형식으로 저장합니다(결과에 `NOTE:` 줄로 표시). 저장본을 다시 열어 채운 칸과 나머지 칸·본문이 맞는지 확인한 뒤에만 결과 파일을 만듭니다.

**그 밖의 한글 작업** (Windows + 한글 필요)

> `보고서.hwp`의 모든 표 바깥 테두리를 0.4mm 실선으로 바꿔줘

테두리·서식, 그림 같은 작업에는 한 줄짜리 명령이 없습니다. 에이전트가 `references/`의 레시피를 읽고 `hwp_com.py`의 세션 도우미 위에 파이썬 스크립트를 작성해 편집·저장·재검증·종료까지 수행합니다. 위의 한 줄 명령보다 시간이 더 걸립니다.

### 4. 환경별로 할 수 있는 일

| 작업 | 한글 없음 (모든 OS) | Windows + 한글 |
|---|---|---|
| HWPX 글·표 구조 읽기 | 가능 | 가능 |
| 글이 있는 위치(표 칸·캡션·머리말), 강제 줄바꿈·쪽 나눔 보기 (HWP·HWPX) | 가능 | 가능 |
| HWPX 표 셀 치환, 한 군데만 치환, 빈 칸 채우기, 표 너비 | 가능 (한 줄 명령) | 가능 |
| HWPX 문단 지우기·옮기기·넣기·합치기, 쪽 나눔 넣기·빼기 | 가능 (한 줄 명령) | 가능 |
| HWPX 표의 행 지우기, 열 너비·칸 여백 바꾸기, 횟수를 확인하는 일괄 치환 | 가능 (한 줄 명령) | 가능 |
| HWPX 캡션 번호 점검·다시 매기기, 본문의 표·그림 참조 확인, 개체 수·레이아웃 위험 점검 | 가능 (한 줄 명령) | 가능 |
| HWP 글 추출 | 가능 (`olefile`) | 가능 |
| HWP ↔ HWPX 변환, PDF 만들기 (여러 파일 한 번에, PDF 일부 쪽만) | 불가 | 가능 (한 줄 명령) |
| 문서 전체 치환, 여러 건 일괄 치환, 누름틀 채우기 (HWP·HWPX) | 불가 | 가능 (한 줄 명령) |
| HWP 양식의 빈 칸 채우기 | 불가 | 가능 (한 줄 명령) |
| HWP에서 한 칸·한 군데 치환, 문단 지우기·옮기기, 표 너비, 표의 행·열·여백 | 불가 | 가능 (한 줄 명령) |
| 쪽별 첫 줄 보기, 두 파일의 쪽 배치 비교, 쪽 이미지(PNG) 만들기 | 불가 | 가능 (한 줄 명령) |
| 다른 도구로 고친 HWPX를 한글로 저장하고 원본과 비교 검증 | 불가 | 가능 (한 줄 명령) |
| 서식·테두리, 그림 | 불가 | 가능 (에이전트가 스크립트 작성) |

### 5. 결과 확인

- 편집 명령이 `OK …; verified; saved …` 줄을 출력하면 검증까지 끝난 것입니다. `hwp_com.py`는 그 뒤 맨 마지막 줄에 `RESULT OK|FAIL <명령> exit=<종료 코드> pages=<쪽수> out=<결과 경로>`를 출력하므로, 자동으로 판정할 때는 이 줄이나 종료 코드를 봅니다. 종료 코드는 0 = 검증 통과, 1 = 검증 실패(기존 결과 파일 유지), 2 = 대상을 찾지 못했거나 사용법·환경 오류, 3 = 한글이 응답하지 않음(`hwp_com.py`)입니다.
- 원본과 결과를 직접 비교하려면 `compare`를 씁니다. 달라진 셀만 출력합니다.

  ```
  python scripts/hwpx_check.py compare 보고서.hwpx 보고서_edited.hwpx
  ```

  ```
  DIFF: table 0 cell (1, 1): text 'Draft / Draft 검토' -> 'Final / Final 검토'
  1 difference(s)
  ```

- 문단까지 비교하려면 `diff`를 씁니다. 더해지거나 빠진 문단과, 생기거나 없어진 강제 쪽 나눔을 위치와 함께 보여줍니다.

  ```
  python scripts/hwpx_check.py diff 보고서.hwpx 보고서_edited.hwpx
  ```

  ```
  - [@3] 기온 본문 (단위 : %) 첫째
  + [@3] 기온 본문 (단위 : ℃) 첫째
  2 changed line(s)
  ```

- 자동 검증은 글자, 표 구조, 강제 쪽 나눔 위치를 봅니다. 쪽수가 달라지면 `NOTE:`로 알려주고, 어느 쪽부터 달라졌는지는 `hwp_com.py layout-diff`로 볼 수 있습니다. 줄 넘침이나 글자 겹침 같은 모양은 결과 파일을 한글에서 열어 직접 확인하세요.
- `verify-edit`와 `rebuild`는 그림 데이터(BinData)를 파일 이름이 아니라 내용으로 비교합니다. 한글은 저장하면서 BinData 이름을 다시 매기므로, 이름만 바뀌고 내용이 같으면 통과하고 `NOTE:`로 알려줍니다. 그림 내용이 바뀌었거나, 빠졌거나, 두 그림이 서로 뒤바뀌었거나, 그림이 다른 그림 데이터를 가리키게 되었으면 실패합니다. 그림을 새로 넣는 편집이면 `--allow pic=1`을 붙이고, 그 그림이 문서에 없던 그림 데이터라면 `--allow bindata=1`도 붙입니다.

### 6. 막힐 때

| 증상 | 해결 |
|---|---|
| 한글 작업이 멈춘 채 끝나지 않음, 또는 `TIMEOUT: Hangul did not finish` | 한글의 "접근 허용" 등 대화상자가 떠 있거나, 파일이 커서 시간이 모자란 경우입니다. 작업 관리자에서 남아 있는 `Hwp.exe`를 끝낸 뒤, `--visible`을 붙여 대화상자가 있는지 확인하세요. 대화상자가 없으면 `--timeout 1200`처럼 제한 시간을 늘립니다. 기본 제한 시간은 180초에 파일 1MB마다 30초를 더한 값입니다. |
| 쪽수가 늘었거나 어떤 쪽이 반쯤 비어 있음 | 강제 쪽 나눔이 엉뚱한 문단에 붙어 있는 경우가 많습니다. `breaks`(또는 `info --breaks`)로 위치를 보고 `page-break 문단 --off`로 뺀 뒤 필요한 곳에 `--on`으로 넣으세요. 어느 쪽부터 달라졌는지는 `layout-diff`로 봅니다. |
| `N body paragraphs start with …` | 그 글자로 시작하는 문단이 여럿입니다. 안내된 번호를 보고 `@번호`나 `글자{{번호}}`로 하나를 정하세요. |
| `not found in … (N of M pair(s))` | 일괄 치환 목록에 문서에 없는 글자가 있습니다. 목록을 고치거나 `--skip-missing`을 붙이세요. |
| `output folder does not exist` | `--out`에 준 폴더가 없습니다. 폴더를 먼저 만들거나 있는 폴더를 주세요. 한글을 띄우기 전에 멈추므로 아무것도 쓰지 않습니다. |
| `output must differ from the source` | 결과를 원본과 같은 이름으로 저장하려 했습니다. 다른 이름을 주거나, 작업용 사본이면 `--in-place`를 쓰세요. |
| 직접 만든 스크립트에서 `pyhwpx`를 불러오다 오류가 남 | 스크립트 이름이 `inspect.py`, `types.py`처럼 파이썬 기본 모듈과 같으면 그 파일이 대신 불려 옵니다. 파일 이름을 바꾸세요. |
| `COM: unavailable (…)` | 괄호 안이 이유입니다. Windows가 아니거나, 한글 또는 `pyhwpx`가 설치되지 않았습니다. |
| 문서를 열 수 없다고 함 | 암호가 걸렸거나 배포용 문서입니다. 스킬은 이를 우회하지 않습니다. 원본 파일을 받아 쓰세요. |
| 같은 문서가 한글에 열려 있음 | 한글에서 닫은 뒤 다시 요청하세요. |
| `not found in table … cell …` | 표 번호나 칸 위치가 다릅니다. "표 목록과 칸 내용을 먼저 보여줘"라고 요청해 위치를 확인하세요. |
| `label … not found` | 그 글자만 들어 있는 칸이 없습니다. `tables --cells`(또는 `info --cells`)로 칸 내용을 확인해, 보이는 그대로 이름을 주세요. `성명:`처럼 기호가 붙어 있으면 기호까지 넣어야 합니다. |
| `label … matches N cells` | 같은 이름의 칸이 여러 개입니다. 안내된 위치를 보고 `이름{{번호}}=값`이나 `--cell 표:행:열=값`으로 하나를 정하세요. |
| `already contains …` / `holds an object or a field` | 채우려는 칸이 비어 있지 않습니다. 있는 글자를 바꾸려면 `replace --cell`이나 `set-cell`, 누름틀이면 누름틀 이름으로 `hwp_com.py fill`을 쓰세요. |
| `spans a tab, line break, field marker, or object` | 바꿀 글자 중간에 탭이나 줄바꿈이 있습니다. 탭 앞뒤를 나눠서 각각 바꾸도록 요청하세요. |

### 스크립트 직접 실행

에이전트 없이 직접 실행할 수도 있습니다 (아무 작업 디렉터리에서나):

```
python scripts/hwpx_check.py text     FILE.hwpx      # 문단별 한 줄 텍스트 (줄바꿈·탭 보존)
python scripts/hwpx_check.py text     FILE.hwpx --structure    # 위치 표시([@12 table 3 (2,1)] 등) + 강제 줄바꿈 ⏎ (--mark-breaks: ⏎만)
python scripts/hwpx_check.py breaks   FILE.hwpx      # 강제 쪽 나눔·단 나눔·구역 시작 위치
python scripts/hwpx_check.py find     FILE.hwpx TEXT # TEXT가 나오는 곳마다 번호와 위치
python scripts/hwpx_check.py sections FILE.hwpx      # 숫자 섹션 순서 (section2 < section10)
python scripts/hwpx_check.py tables   FILE.hwpx      # 표/셀 주소·병합 형상·셀별 텍스트 (--brief: 표당 한 줄, --cells: 칸당 한 줄)
python scripts/hwpx_check.py compare  BEFORE.hwpx AFTER.hwpx   # 표 변경 감지 시 exit 1
python scripts/hwpx_check.py diff     BEFORE.hwpx AFTER.hwpx   # 달라진 문단과 강제 쪽 나눔, 있으면 exit 1
python scripts/hwpx_check.py manifest FILE.hwpx      # manifest/spine 구조 검증
python scripts/hwp_text.py FILE.hwp --out out.txt    # HWP 5.0 텍스트 추출 + UTF-8 왕복 검증
python scripts/hwp_text.py FILE.hwp --structure      # 위치 표시 + 강제 줄바꿈 ⏎ + 쪽 나눔 (--mark-breaks: ⏎만)
python scripts/hwpx_edit.py replace FILE.hwpx --cell 0:0:0 Draft Final  # 대상 셀만 치환 + 자동 검증
python scripts/hwpx_edit.py replace FILE.hwpx OLD NEW --anchor 궁평항 --move right   # 글자로 칸을 가리켜 치환
python scripts/hwpx_edit.py replace FILE.hwpx OLD NEW --nth 2            # 2번(0부터) 한 군데만 (--after 기준문구: 그 뒤 첫 번째)
python scripts/hwpx_edit.py fill    FILE.hwpx 성명=홍길동 --below 비고=없음 --cell 0:1:1=총무팀   # 빈 칸 채우기 + 자동 검증
python scripts/hwpx_edit.py width   FILE.hwpx --table 0 --mm 150        # 표 너비 조절 + 자동 검증
python scripts/hwpx_edit.py width   FILE.hwpx --table 0 --mm 150 --out 결과.hwpx   # 결과 경로 지정
python scripts/hwpx_edit.py delete-range FILE.hwpx 시작 끝               # 시작 문단부터 끝 문단 앞까지 삭제 (--inclusive: 끝 포함)
python scripts/hwpx_edit.py move-range   FILE.hwpx 시작 끝 --before 대상  # 문단 범위 이동 (--after 대상)
python scripts/hwpx_edit.py insert-after FILE.hwpx 기준 "넣을 글"         # 기준 문단 뒤에 같은 모양의 문단 추가 (--like 문단)
python scripts/hwpx_edit.py join         FILE.hwpx 문단                  # 다음 문단을 합침 (--line-breaks: 문단 안 강제 줄바꿈 제거)
python scripts/hwpx_edit.py page-break   FILE.hwpx 문단 --off            # 강제 쪽 나눔 빼기 (--on: 넣기)
python scripts/hwpx_edit.py page-break   작업본.hwpx 문단 --off --in-place  # 작업용 사본을 그대로 고치기
python scripts/hwpx_edit.py replace-batch FILE.hwpx --pairs 목록.tsv    # OLD<TAB>NEW[<TAB>횟수[<TAB>범위]] 일괄 치환, 횟수가 다르면 아무것도 쓰지 않음
python scripts/hwpx_edit.py set-cell     FILE.hwpx 0:1:2 새값 --expect 기존값  # 칸이 기대한 글자일 때만 바꿈 (--loose, --collapse)
python scripts/hwpx_edit.py delete-row   FILE.hwpx --table 0 --row 3 [--count N]   # 표 행 삭제
python scripts/hwpx_edit.py col-width    FILE.hwpx --table 0 --col 2 --mm 18 --take-from 1   # 열 너비 조절, 표 전체 너비 유지
python scripts/hwpx_edit.py cell-margin  FILE.hwpx --table 0 --left 141 --right 141 [--cells]   # 표/칸 안쪽 여백
python scripts/hwpx_edit.py insert-before FILE.hwpx 기준 "넣을 글"        # 기준 문단 앞에 문단 추가
python scripts/hwpx_edit.py renumber     FILE.hwpx --restart 문단 [--type all]  # 캡션 번호 새로 시작(newNum) + 번호 동기화
python scripts/hwpx_edit.py numbering    FILE.hwpx --in-cells --type NONE        # 개체의 번호 종류 변경
python scripts/hwpx_check.py captions    FILE.hwpx                  # 캡션 번호 점검 (MISMATCH, DUPLICATE, LEADING-EMPTY)
python scripts/hwpx_check.py numbered    FILE.hwpx                  # 번호를 쓰는 개체 목록 (셀 안 그림 포함)
python scripts/hwpx_check.py refs        FILE.hwpx                  # <표 1.2.1> 참조가 캡션에 있는지 확인
python scripts/hwpx_check.py objects     FILE.hwpx                  # 표·그림·수식 등 개체 수 (BEFORE AFTER --allow pic=-1: 비교)
python scripts/hwpx_check.py verify-edit BEFORE.hwpx AFTER.hwpx     # 편집 결과를 한 번에 검증 (RESULT OK|FAIL)
python scripts/hwpx_check.py lint        FILE.hwpx                  # 레이아웃 위험 점검 (L001–L006)

# 아래는 Windows + 한글 + pyhwpx 필요
python scripts/hwp_com.py probe                      # COM 사용 가능 여부 (--launch: 한글을 한 번 실행해 확인)
python scripts/hwp_com.py selftest                   # 샘플 문서로 모든 명령을 점검 (--keep: 결과 파일 보존)
python scripts/hwp_com.py info    FILE.hwp           # 쪽수, 표 목록, 누름틀 이름·값 (--cells: 칸 내용까지)
python scripts/hwp_com.py info    FILE.hwp --structure --breaks --find TEXT   # 위치가 붙은 문단, 강제 쪽 나눔, TEXT가 나오는 곳
python scripts/hwp_com.py pages   FILE.hwp           # 쪽마다 첫 줄과 글자 수, 글자가 적은 쪽 표시
python scripts/hwp_com.py layout-diff BEFORE.hwp AFTER.hwp     # 쪽수·문단·쪽 나눔·쪽 시작 비교, 다르면 exit 1
python scripts/hwp_com.py convert FILE.hwp --out FILE.hwpx     # HWP ↔ HWPX, PDF 변환 + 자동 검증
python scripts/hwp_com.py replace FILE.hwp OLD NEW             # 문서 전체 치환 + 자동 검증
python scripts/hwp_com.py replace FILE.hwp --pairs 목록.tsv     # 여러 건 일괄 치환, 검증은 한 번 (--skip-missing)
python scripts/hwp_com.py replace FILE.hwp OLD NEW --nth 2     # hwpx_edit.py와 같은 옵션을 .hwp에도 (--after, --cell, --anchor)
python scripts/hwp_com.py delete-range FILE.hwp 시작 끝         # 문단 명령·page-break·width도 같은 이름으로 .hwp에
python scripts/hwp_com.py fill    FILE.hwp 성명=홍길동          # 누름틀(없으면 '성명' 오른쪽 빈 칸) 채우기 + 자동 검증
python scripts/hwp_com.py replace FILE.hwp OLD NEW --visible   # 한글 창을 보이게 실행 (대화상자 확인용)
python scripts/hwp_com.py rebuild  원본.hwp 편집본.hwpx --out 결과.hwp    # 다른 도구로 고친 HWPX를 한글로 저장하고 원본과 비교 검증 (BinData는 이름이 아니라 내용으로 비교)
python scripts/hwp_com.py render   FILE.hwp --page 3 --out p3.png       # 쪽 이미지(PNG) (--pages A-B --outdir DIR, --dpi, --clip)
python scripts/hwp_com.py layout-diff BEFORE.hwp AFTER.hwp --render-changed DIR   # 달라진 쪽 이미지와 비교 시트
python scripts/hwp_com.py convert A.hwp B.hwp --outdir DIR --to hwpx   # 여러 파일 변환 (한 번의 한글 실행)
python scripts/hwp_com.py convert FILE.hwp --out FILE.pdf --pages 3-5  # PDF 일부 쪽만
python scripts/hwp_com.py pages   FILE.hwp --range 40-60 --tsv         # 쪽 범위만, 탭 구분
python scripts/hwp_com.py replace FILE.hwp OLD NEW --expect-pages same # 쪽수가 달라지면 실패 (convert, fill, rebuild, XML 경로 명령 공통)
python scripts/hwp_com.py convert FILE.hwp --out X.hwpx --done-file done.txt --log run.log --quiet   # 긴 작업: 마지막 줄 RESULT, 완료 파일, 로그
```

## 검증 원칙

- 원본은 절대 수정하지 않고 결과를 별도 경로로 저장합니다. `--in-place`는 작업용 사본에만 씁니다.
- 저장본을 다시 열어 확인합니다: 서식 변경(너비 ±30 HU 허용오차, 병합 형상, 셀별 텍스트·탭·줄바꿈), 치환(대상 위치 확인 + 대상 밖 동일 텍스트 보존), 추출(숫자 섹션 순서, 한글·한자·확장 유니코드 UTF-8 왕복).
- 검증 실패 시 기존 결과 파일을 덮어쓰지 않습니다.
- 암호/배포용 문서는 열기를 시도하지 않고 보고합니다.

## 구성

```
SKILL.md                        스킬 본체 (성공 기준, 세션 수명주기, API 함정)
VERSION                         버전 (스크립트마다 --version으로 출력)
CHANGELOG.md                    버전별 변경 내용과 실제 한글 검증 기록
references/
  control-recipes.md            세션·서식·표·너비·종료/검증 레시피
  content-editing.md            COM 텍스트/표/그림/누름틀 편집
  hwpx-xml-editing.md           한글 없는 HWPX XML 직접 편집
  without-hangul.md             HWP 바이너리 읽기 + 외부 라이브러리 경로
  report-conventions.md         보고서 규칙: 캡션 번호, 숫자 뒤 조사
scripts/
  hwpx_check.py                 HWPX 읽기·검증: 위치가 붙은 텍스트, 쪽 나눔, 찾기, 비교, 캡션·참조·개체 수·레이아웃 점검 (표준 라이브러리만)
  hwp_text.py                   HWP 텍스트 추출, 위치·줄바꿈 표시 (olefile)
  hwpx_edit.py                  단발성 편집 + 검증: 셀·한 군데·일괄 치환, 빈 칸 채우기, 표 너비·행·열·여백, 문단 명령, 캡션 번호 (표준 라이브러리만)
  hwpx_lib.py                   hwpx_check.py·hwpx_edit.py가 함께 쓰는 HWPX 읽기·쓰기 모듈 (표준 라이브러리만)
  hwp_com.py                    한글(COM) 실행: 환경 점검, 변환, 전체·일괄 치환, 양식 채우기, hwpx_edit 명령을 .hwp에, 쪽 배치 비교, 쪽 이미지 + 검증, 세션 도우미 (pyhwpx)
  imgutil.py                    쪽 이미지 처리: BMP→PNG, 자르기, 비교 시트 (표준 라이브러리만, hwp_com.py가 사용)
dev/improvements/               1.1.0 개선 작업 지시서와 검증 스크립트 (스킬을 쓰는 데는 필요 없음)
```

## 참고 프로젝트

이 스킬은 아래 프로젝트들과 한컴 공식 자동화 문서를 참고해 작성했습니다. 괄호 안은 2026-12-15에 확인한 라이선스이고, 확인 근거와 이 저장소에서 쓴 곳은 [NOTICE.md](NOTICE.md)에 있습니다.

- [jkf87/hwp-mcp](https://github.com/jkf87/hwp-mcp) — HWP MCP 서버. COM 편집 레시피와 HWP 텍스트 추출 코드의 바탕 (MIT)
- [Canine89/hwpxskill](https://github.com/Canine89/hwpxskill) — HWPX XML 편집 스킬. 직접 편집 규칙 참고, 코드는 가져오지 않음 (라이선스 표시 없음)
- [edwardkim/rhwp](https://github.com/edwardkim/rhwp) — Rust/WASM HWP 뷰어·에디터. 소개만 (MIT)
- [neolord0/hwplib](https://github.com/neolord0/hwplib) — Java HWP 라이브러리. 소개만 (Apache-2.0)
- [chrisryugj/kordoc](https://github.com/chrisryugj/kordoc) — 한국 공문서 변환 라이브러리·CLI·MCP. 소개만 (MIT)

## 라이선스

이 저장소는 MIT 라이선스입니다([LICENSE](LICENSE)). 참고 프로젝트별 라이선스와 번들 스크립트의 출처는 [NOTICE.md](NOTICE.md)에 있습니다.
