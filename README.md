# hwp-control

한컴 한글 HWP/HWPX 문서를 AI 코딩 에이전트(Codex CLI, Claude Code 등)가 안전하게 제어·검증하기 위한 스킬입니다.

- **하이브리드 접근**: Windows COM 자동화(한글 엔진 직접 제어) + 한글 없이 HWPX XML 직접 편집
- **자체 완결형**: 폴더 하나만 복사하면 어느 머신·어느 작업 디렉터리에서든 동작 (외부 저장소 의존 없음)
- **검증 우선**: 모든 편집은 저장본을 다시 열어 확인하기 전까지 성공으로 간주하지 않음
- **번들 스크립트**: 셀별 텍스트/병합 형상 비교, 숫자 섹션 순서, manifest/spine 검증, HWP 바이너리 텍스트 추출, 셀 치환·빈 칸 채우기·표 너비 단발성 편집(검증 내장), 한글(COM) 실행으로 형식 변환·전체 치환·양식 채우기(검증 내장)

## 요구 사항

| 작업 경로 | 필요한 것 |
|---|---|
| COM 제어 (한글을 띄워 편집·서식·표 구조) | Windows + 한컴 한글(2010~2022, NEO) + `pip install pyhwpx` (`pywin32` 자동 설치) |
| HWPX 편집·검증 (한글 불필요) | Python 3.9+ — 표준 라이브러리만 사용 |
| HWP 텍스트 추출 (한글 불필요) | Python 3.9+ + `pip install olefile` |

실측 검증 환경: Hancom Office NEO 9.6.1 / pyhwpx 1.7.2. 다른 버전에서는 `hasattr`로 API 존재를 먼저 확인하고 저장 결과 검증으로 판정하세요. 버전별 호환성은 [SKILL.md](SKILL.md)의 Version compatibility 참고.

`scripts/hwp_com.py`는 Windows 11 / 한글 9.6.1 / pyhwpx 1.7.2에서 `selftest` 10단계를 모두 통과했습니다. 한글 실행·보안 모듈 등록·종료, `info`, `convert`(HWP→HWPX, HWP→PDF, HWPX→HWP), `replace`(HWP·HWPX), 누름틀 `fill`, 그리고 `hwpx_edit.py`로 고친 파일(셀 치환, 표 너비)을 한글이 다시 여는 것까지입니다. 그 뒤 `selftest`에 빈 칸 채우기 4단계가 더해져 지금은 14단계인데, 이 4단계는 한글을 흉내 낸 대역으로만 시험했고 실제 한글에서는 아직 돌려 보지 못했습니다. 샘플은 작게 만든 문서라서 실제 양식에서는 다루지 못한 경우가 나올 수 있습니다. 처음 쓰는 컴퓨터나 다른 한글 버전에서는 아래 두 명령으로 먼저 확인하세요.

```
python scripts/hwp_com.py probe --launch    # 한글 실행·보안 모듈 등록·종료
python scripts/hwp_com.py selftest          # 샘플 문서를 만들어 모든 명령을 실행, 단계별 PASS/FAIL 출력
```

`selftest`는 임시 폴더에 샘플 문서(문단, 2×2 표, 누름틀)를 만들고 변환·치환·누름틀 채우기·빈 칸 채우기와 한글 없는 HWPX 편집 결과를 한글이 다시 여는지까지 확인합니다. 사용자 문서는 건드리지 않고, 실패하면 임시 폴더를 남겨 경로를 알려줍니다.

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

**표의 한 칸만 고치기** (한글 불필요)

> `보고서.hwpx` 첫 번째 표 2행 2열의 Draft를 Final로 바꿔줘. 다른 칸과 본문은 그대로 둬

```
python scripts/hwpx_edit.py replace 보고서.hwpx --cell 0:1:1 Draft Final
```

```
OK replace table 0 cell (1,1): 'Draft' -> 'Final' (2 occurrence(s)); verified; saved …/보고서_edited.hwpx
```

`--cell 표:행:열`은 모두 0부터 셉니다. 그 칸 안의 일치 항목을 모두 바꾸며, 글자 일부에만 서식이 걸려 단어가 나뉘어 저장된 경우도 찾습니다. 찾는 글자 사이에 탭·줄바꿈·누름틀 경계가 끼어 있으면 바꾸지 않고 오류(종료 코드 2)를 냅니다.

**표 너비 맞추기** (한글 불필요)

> `보고서.hwpx` 첫 번째 표를 100mm로 줄여줘

```
python scripts/hwpx_edit.py width 보고서.hwpx --table 0 --mm 100
```

```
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
```

한글을 보이지 않게 따로 실행해 바꾼 뒤, 저장본을 다시 열어 바뀐 곳 외에는 글과 표 구조가 그대로인지 확인합니다. 쪽수가 달라지면 `NOTE:` 줄로 알려줍니다.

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

`.hwp` 문서의 표 한 칸이나 표 너비를 고칠 때는 HWPX로 바꾼 뒤 위의 `hwpx_edit.py` 명령을 쓰고, 결과를 다시 `.hwp`로 바꿉니다.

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
OK fill table 0 cell (0,1) [성명] = '홍길동', table 0 cell (1,1) [소속] = '총무팀'; verified; saved …/신청서_edited.hwpx
```

`tables --cells`는 모든 표의 칸을 `표 (행,열) '내용'` 형식으로 보여줍니다. `성명=홍길동`은 내용 전체가 `성명`인 칸을 찾아(띄어쓰기는 무시하므로 `성  명`도 찾습니다) 그 오른쪽 칸에 값을 넣습니다. 병합된 칸도 처리합니다.

- 아래 칸에 넣기: `--below 비고=없음`
- 칸을 직접 지정하기: `--cell 0:1:1=총무팀` (표:행:열, 0부터)
- 같은 이름의 칸이 여러 개일 때: 명령이 멈추고 위치를 알려줍니다. `성명{{1}}=홍길동`처럼 몇 번째인지(0부터) 정하거나 `--cell`을 씁니다.
- 대상 칸에 이미 글자·그림·누름틀이 있으면 덮어쓰지 않고 멈춥니다(종료 코드 2). 있는 글자를 바꾸려면 `replace --cell`을 씁니다.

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
| HWPX 표 셀 치환, 빈 칸 채우기, 표 너비 | 가능 (한 줄 명령) | 가능 |
| HWP 글 추출 | 가능 (`olefile`) | 가능 |
| HWP ↔ HWPX 변환, PDF 만들기 | 불가 | 가능 (한 줄 명령) |
| 문서 전체 치환, 누름틀 채우기 (HWP·HWPX) | 불가 | 가능 (한 줄 명령) |
| HWP 양식의 빈 칸 채우기 | 불가 | 가능 (한 줄 명령) |
| 서식·테두리, 그림 | 불가 | 가능 (에이전트가 스크립트 작성) |

### 5. 결과 확인

- 편집 명령의 마지막 줄이 `OK …; verified; saved …`이면 검증까지 끝난 것입니다. 종료 코드는 0 = 검증 통과, 1 = 검증 실패(기존 결과 파일 유지), 2 = 대상을 찾지 못했거나 사용법·환경 오류, 3 = 한글이 응답하지 않음(`hwp_com.py`)입니다.
- 원본과 결과를 직접 비교하려면 `compare`를 씁니다. 달라진 셀만 출력합니다.

  ```
  python scripts/hwpx_check.py compare 보고서.hwpx 보고서_edited.hwpx
  ```

  ```
  DIFF: table 0 cell (1, 1): text 'Draft / Draft 검토' -> 'Final / Final 검토'
  1 difference(s)
  ```

- 자동 검증은 글자와 표 구조만 봅니다. 줄 넘침이나 쪽수 변화는 결과 파일을 한글에서 열어 직접 확인하세요.

### 6. 막힐 때

| 증상 | 해결 |
|---|---|
| 한글 작업이 멈춘 채 끝나지 않음, 또는 `TIMEOUT: Hangul did not respond` | 한글의 "접근 허용" 등 대화상자가 떠 있는 경우입니다. 작업 관리자에서 남아 있는 `Hwp.exe`를 끝낸 뒤, 에이전트에게 "창을 보이게 해서 다시 실행해줘"라고 하거나 명령에 `--visible`을 붙여 대화상자를 확인하세요. |
| `COM: unavailable (…)` | 괄호 안이 이유입니다. Windows가 아니거나, 한글 또는 `pyhwpx`가 설치되지 않았습니다. |
| 문서를 열 수 없다고 함 | 암호가 걸렸거나 배포용 문서입니다. 스킬은 이를 우회하지 않습니다. 원본 파일을 받아 쓰세요. |
| 같은 문서가 한글에 열려 있음 | 한글에서 닫은 뒤 다시 요청하세요. |
| `not found in table … cell …` | 표 번호나 칸 위치가 다릅니다. "표 목록과 칸 내용을 먼저 보여줘"라고 요청해 위치를 확인하세요. |
| `label … not found` | 그 글자만 들어 있는 칸이 없습니다. `tables --cells`(또는 `info --cells`)로 칸 내용을 확인해, 보이는 그대로 이름을 주세요. `성명:`처럼 기호가 붙어 있으면 기호까지 넣어야 합니다. |
| `label … matches N cells` | 같은 이름의 칸이 여러 개입니다. 안내된 위치를 보고 `이름{{번호}}=값`이나 `--cell 표:행:열=값`으로 하나를 정하세요. |
| `already contains …` / `holds an object or a field` | 채우려는 칸이 비어 있지 않습니다. 있는 글자를 바꾸려면 `replace --cell`, 누름틀이면 누름틀 이름으로 `hwp_com.py fill`을 쓰세요. |
| `spans a tab, line break, field marker, or object` | 바꿀 글자 중간에 탭이나 줄바꿈이 있습니다. 탭 앞뒤를 나눠서 각각 바꾸도록 요청하세요. |

### 스크립트 직접 실행

에이전트 없이 직접 실행할 수도 있습니다 (아무 작업 디렉터리에서나):

```
python scripts/hwpx_check.py text     FILE.hwpx      # 문단별 한 줄 텍스트 (줄바꿈·탭 보존)
python scripts/hwpx_check.py sections FILE.hwpx      # 숫자 섹션 순서 (section2 < section10)
python scripts/hwpx_check.py tables   FILE.hwpx      # 표/셀 주소·병합 형상·셀별 텍스트 (--brief: 표당 한 줄, --cells: 칸당 한 줄)
python scripts/hwpx_check.py compare  BEFORE.hwpx AFTER.hwpx   # 변경 감지 시 exit 1
python scripts/hwpx_check.py manifest FILE.hwpx      # manifest/spine 구조 검증
python scripts/hwp_text.py FILE.hwp --out out.txt    # HWP 5.0 텍스트 추출 + UTF-8 왕복 검증
python scripts/hwpx_edit.py replace FILE.hwpx --cell 0:0:0 Draft Final  # 대상 셀만 치환 + 자동 검증
python scripts/hwpx_edit.py fill    FILE.hwpx 성명=홍길동 --below 비고=없음 --cell 0:1:1=총무팀   # 빈 칸 채우기 + 자동 검증
python scripts/hwpx_edit.py width   FILE.hwpx --table 0 --mm 150        # 표 너비 조절 + 자동 검증
python scripts/hwpx_edit.py width   FILE.hwpx --table 0 --mm 150 --out 결과.hwpx   # 결과 경로 지정

# 아래는 Windows + 한글 + pyhwpx 필요
python scripts/hwp_com.py probe                      # COM 사용 가능 여부 (--launch: 한글을 한 번 실행해 확인)
python scripts/hwp_com.py selftest                   # 샘플 문서로 모든 명령을 점검 (--keep: 결과 파일 보존)
python scripts/hwp_com.py info    FILE.hwp           # 쪽수, 표 목록, 누름틀 이름·값 (--cells: 칸 내용까지)
python scripts/hwp_com.py convert FILE.hwp --out FILE.hwpx     # HWP ↔ HWPX, PDF 변환 + 자동 검증
python scripts/hwp_com.py replace FILE.hwp OLD NEW             # 문서 전체 치환 + 자동 검증
python scripts/hwp_com.py fill    FILE.hwp 성명=홍길동          # 누름틀(없으면 '성명' 오른쪽 빈 칸) 채우기 + 자동 검증
python scripts/hwp_com.py replace FILE.hwp OLD NEW --visible   # 한글 창을 보이게 실행 (대화상자 확인용)
```

## 검증 원칙

- 원본은 절대 수정하지 않고 결과를 별도 경로로 저장합니다.
- 저장본을 다시 열어 확인합니다: 서식 변경(너비 ±30 HU 허용오차, 병합 형상, 셀별 텍스트·탭·줄바꿈), 치환(대상 위치 확인 + 대상 밖 동일 텍스트 보존), 추출(숫자 섹션 순서, 한글·한자·확장 유니코드 UTF-8 왕복).
- 검증 실패 시 기존 결과 파일을 덮어쓰지 않습니다.
- 암호/배포용 문서는 열기를 시도하지 않고 보고합니다.

## 구성

```
SKILL.md                        스킬 본체 (성공 기준, 세션 수명주기, API 함정)
references/
  control-recipes.md            세션·서식·표·너비·종료/검증 레시피
  content-editing.md            COM 텍스트/표/그림/누름틀 편집
  hwpx-xml-editing.md           한글 없는 HWPX XML 직접 편집
  without-hangul.md             HWP 바이너리 읽기 + 외부 라이브러리 경로
scripts/
  hwpx_check.py                 HWPX 검증 헬퍼 (표준 라이브러리만)
  hwp_text.py                   HWP 텍스트 추출 (olefile)
  hwpx_edit.py                  단발성 셀 치환/빈 칸 채우기/표 너비 편집 + 검증 (표준 라이브러리만)
  hwp_com.py                    한글(COM) 실행: 환경 점검, 변환, 전체 치환, 양식 채우기(누름틀·빈 칸) + 검증, 세션 도우미 (pyhwpx)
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
