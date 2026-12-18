# hwp-control 스킬 검토: Agent Skills best practices 기준

- 검토일: 2026-12-18
- 대상: 1.1.0, 커밋 `c92a06d`
- 기준 문서: [Skill authoring best practices](https://platform.claude.com/docs/en/agents-and-tools/agent-skills/best-practices)의 본문과 마지막 "Checklist for effective Skills"
- 범위: 검토 기록만 남겼고 스킬 파일은 바꾸지 않았습니다.
- 관련 문서: 같은 날 받은 현장 피드백 [field-feedback-bindata.md](field-feedback-bindata.md), 두 문서를 합친 우선순위 [../BACKLOG.md](../BACKLOG.md)

## 총평

스크립트와 검증 설계는 문서가 권하는 수준보다 좋고, frontmatter도 규칙을 모두 지킵니다. 가장 큰 문제는 SKILL.md의 정보 구조입니다. 줄 수 기준(500줄 미만)은 통과하지만 실제 분량이 크고, 이미 있던 기능을 스킬을 쓰던 에이전트가 찾지 못한 기록이 저장소에 남아 있습니다. Claude가 스킬을 제대로 쓰는지 보는 평가 세트도 없습니다.

## 체크리스트 대조

| 항목 | 판정 | 근거 |
|---|---|---|
| `name` 규칙 (64자 이내, 소문자·숫자·하이픈, 예약어 없음) | ✅ | `hwp-control`, 11자 |
| `description` 규칙 (1,024자, XML 태그 없음, 3인칭) | ✅ | 250자 |
| 하는 일과 쓰는 때를 모두 적음 | ✅ | "Use when …" 포함 |
| 구체적이고 핵심 용어 포함 | △ | 한국어 핵심어가 없고 주요 기능이 빠짐 (R2) |
| 본문 500줄 미만 | △ | 212줄이지만 33.6K자 (R1) |
| 세부 내용은 별도 파일로 | △ | 레퍼런스와 중복이 많음 (R3) |
| 시간이 지나면 낡는 정보 없음 | △ | selftest 버전 이력, 외부 프로젝트 버전 정보 (R9) |
| 용어 일관성 | △ | "numbering"이 두 가지 뜻, 명령 축약 표기가 섞임 (R1, R3) |
| 예시가 구체적 | ✅ | `성명=홍길동`, `--anchor 궁평항 --move right` |
| 참조는 SKILL.md에서 한 단계 | ✅ | 레퍼런스 5개 모두 SKILL.md에서 직접 링크 |
| 100줄 넘는 레퍼런스에 목차 | ❌ | `hwpx-xml-editing.md`(138줄)에 목차 없음 (R5) |
| 워크플로 단계가 명확함 | △ | 검증 절차가 여러 섹션에 흩어져 있음 (R4) |
| 스크립트가 문제를 직접 해결 | ✅ | 임시 파일 → 다시 열기 → 검증 → 교체, 종료 코드 0/1/2/3 |
| 오류 메시지가 도움이 됨 | ✅ | `run: pip install pyhwpx`, `rerun with --visible and click 접근 허용` |
| 근거 없는 상수 없음 | △ | 일부 상수에 근거 주석이 없음 (R8) |
| 필요 패키지 명시 | ✅ | pyhwpx, pywin32, olefile, Python 3.9+; 환경 점검용 `probe` |
| 스크립트 문서화 | ✅ | 모듈 docstring에 사용법과 의미 |
| Windows식 경로(`\`) 없음 | △ | `SKILL.md:181`. 레지스트리 키의 `\`는 정상 |
| 중요 작업의 검증 단계와 반복 확인 | ✅ | `verify-edit`, `layout-diff`, `--expect-pages`. 단 `verify-edit`의 BinData 비교에 오판정 버그가 있었음, 1.1.1에서 수정 ([field-feedback-bindata.md](field-feedback-bindata.md)) |
| 평가 3개 이상 | ❌ | 스크립트 테스트만 있음 (R6) |
| Haiku·Sonnet·Opus로 테스트 | ❌ | 기록 없음 (R6) |
| 실제 사용 시나리오로 테스트 | ✅ | 16~80MB 실제 보고서로 받은 현장 피드백 |

## 주요 발견 (중요한 순서)

### R1. [높음] 줄 수 기준만 통과했고, 실제 분량 때문에 기능을 못 찾은 사례가 있음

- 분량: 212줄이지만 33,593자, 약 4,900단어입니다. 한 줄 평균 158자, 400자 넘는 줄 19개, 가장 긴 줄은 2,007자입니다(`SKILL.md:93`). 한 줄 60~80자로 다시 나누면 420~560줄 정도입니다.
- 커져 온 과정: 줄 수는 118 → 215로 늘었지만 글자 수는 10.6K → 34.3K로 3.2배가 됐습니다. `WORK_ORDER.md:196`의 지시("Keep SKILL.md < 320 lines: move detail into references") 가운데 줄 수 제한만 지켜졌습니다.
- 명령 표: "Fast path" 섹션 하나가 본문의 52%(17.4K자)입니다.
  - 37행인데 정렬 기준이 없습니다. COM 행 13개가 섞여 있고, 일괄 변환(`SKILL.md:60`)이 기본 변환(`:66`)보다 앞에 있습니다.
  - 10개 행이 `…` 축약이나 경로를 뺀 `hwpx_edit.py`를 씁니다. 같은 문서의 "Always pass absolute paths" 규칙과 어긋납니다.
- 못 찾은 증거: 1.0.0 기준 커밋 `1d38747`의 SKILL.md에는 이미 `pages`, `layout-diff`, `replace --pairs`가 표에 있었습니다. 그런데 현장 에이전트는 이렇게 했습니다.
  - 쪽 배치를 PDF 변환과 PyMuPDF로만 비교하며 약 14번 반복했습니다(`field-notes-reformat.md:8-9`).
  - "Not tested: `layout-diff` and `replace --pairs`"라고 적었습니다(`field-feedback-edit.md:9`).
  - 이미 있던 `--like` 옵션을 새 기능으로 요청했습니다.
- `WORK_ORDER.md:22-30`이 이 요청 다섯 건을 "Already present"로 정리했습니다. 문서의 "Observe how Claude navigates Skills"가 말하는 *missed connections*(링크된 내용을 따라가지 못함) 신호입니다. 대응은 구조를 고치는 대신 표에 행을 더하는 쪽이었습니다.

### R2. [높음] description에 찾아질 핵심어가 부족함

- 사용자는 한국어로 요청하는데 `한글 문서`, `한컴`, `누름틀`, `쪽 나눔`, `캡션 번호` 같은 말이 설명에 없습니다.
- 변환(HWP/HWPX/PDF), 문단 삭제·이동, 쪽 배치 비교 같은 주요 기능도 빠져 있습니다.
- README도 스킬이 자동으로 붙지 않을 때를 대비해 직접 부르는 법을 안내합니다(`README.md:59`).
- 스킬이 많으면 일부 클라이언트는 설명 앞부분만 보여 주므로 핵심어를 앞 200자 안에 두는 편이 안전합니다.

제안 문안 (519자, 3인칭, XML 태그 없음, 앞 200자에 핵심어):

```yaml
description: Reads, edits, and verifies Hancom Hangul (한글/한컴오피스) .hwp and .hwpx documents: text extraction, find and replace, 누름틀 and table-cell form filling, table and column widths, paragraph delete/move/insert, forced page breaks (쪽 나눔), caption numbering (표/그림 번호), HWP/HWPX/PDF conversion, and page-layout comparison. Use when the user mentions an .hwp or .hwpx file, 한글 문서, or 한컴오피스 and wants to read, change, fill, convert, or check it. HWPX work needs only Python; .hwp editing and conversion need Windows with Hangul (COM).
```

### R3. [중간] 중복되거나 낡은 내용, 서로 어긋나는 안내

- Choose the mechanism 표(`SKILL.md:119-127`)는 첫 릴리스(`a95a53e`) 그대로입니다. 표 너비를 "HWPML2X block exchange"로 바꾸라고 하는데, 빠른 경로는 `hwp_com.py width`를 안내합니다. 같은 작업에 방법이 둘이라 문서가 피하라는 "too many options"에 해당합니다. 이 표의 "numbering"은 문단 번호인지 캡션 번호(`numbering` 명령)인지도 모호합니다.
- Known COM API bugs: 11개 항목 중 10개가 레퍼런스에도 있습니다. 빠진 하나는 `AllReplace` 뒤 누름틀 안내문 문제입니다.
- Observed in field use: 모든 항목이 `content-editing.md:140-153`에도 있습니다.
- Testing on another machine: README와 겹치는 사람용 설치 안내입니다.
- selftest 이력(`SKILL.md:93`): CHANGELOG에 들어갈 내용입니다.
- 원본 보호, `--in-place` 제한, UTF-8 출력 안내가 각각 3~5번 반복됩니다.

### R4. [중간] 따라 할 수 있는 작업 체크리스트가 없음

권장 흐름이 Reading, Long jobs, Success criteria 같은 여러 섹션에 흩어져 있습니다. 한곳에 모으면 다음과 같습니다.

1. 대상 위치를 먼저 확인 (`text --structure`, `tables --cells`, `find`, `info --structure --breaks`)
2. 작업용 사본에서 편집 (첫 편집은 `--out`, 이어지는 편집은 `--in-place`; 여러 건이면 횟수를 적은 `--pairs`)
3. 검증 (`verify-edit`)
4. 구조를 바꿨다면 쪽 배치 비교 (`--expect-pages same`, `layout-diff`, 필요하면 `render`)
5. 한글에서 눈으로 확인

문서가 권하는 형태는 복사해서 쓰는 체크리스트입니다. R1의 쪽수 확인 누락을 막는 데 가장 효과적입니다.

### R5. [중간] 레퍼런스 목차와 부분 읽기 위험

- `hwpx-xml-editing.md`는 138줄, 13개 섹션인데 목차가 없습니다. 1.1.0에서 더한 핵심 섹션 네 개(Layout drift checklist, Cell margin precedence, Narrow columns, Caption numbering)가 모두 95번째 줄 이후라서, 문서가 경고하듯 `head -100`으로 미리 보면 놓칩니다.
- `content-editing.md`의 목차에 "Moving and deleting paragraphs"(`:144`)가 없습니다.
- `SKILL.md:10`은 `rg`/`Select-String`으로 필요한 부분만 찾아 읽으라고 합니다. 부분 읽기를 권하는 데다 `rg`가 설치되어 있다고 가정합니다. 레퍼런스가 111~352줄로 작으니 필요한 파일은 통째로 읽게 하는 편이 안전합니다.

### R6. [중간] Claude 행동 평가가 없음

`dev/improvements/verify_improvements.py`의 65개 점검과 한글에서 도는 42단계 `selftest`는 스크립트가 맞게 동작하는지를 봅니다. 문서가 말하는 평가는 "이 요청을 받은 Claude가 올바른 명령을 고르는가"입니다. 예:

```json
{"skills": ["hwp-control"],
 "query": "보고서.hwp에서 '가. 기온'부터 '나. 강수량' 앞까지 지우고, 쪽수가 바뀌면 알려줘",
 "files": ["evals/files/보고서.hwp"],
 "expected_behavior": ["info --structure로 대상 문단을 먼저 확인한다",
   "hwp_com.py delete-range를 쓰고 원본을 덮어쓰지 않는다",
   "--expect-pages same 또는 layout-diff로 쪽수를 확인한다 (PDF 변환·직접 작성한 XML 코드를 쓰지 않는다)"]}
```

여기에 누름틀 없는 양식 채우기(`tables --cells` → `fill`)와 HWP를 PDF로 변환(`convert`)을 더해 세 개를 만들고, Haiku·Sonnet·Opus로 각각 실행합니다.

스크립트 테스트에도 빈틈이 있습니다. `selftest` 샘플에 그림이 없어서 `rebuild`의 BinData 오판정이 42/42 통과 속에 숨어 있었습니다([field-feedback-bindata.md](field-feedback-bindata.md) B1).

### R7~R10. [낮음]

- R7. `dev/`가 스킬 폴더 안에 있습니다. 폴더를 통째로 복사하라는 안내대로 설치하면 AI 에이전트에게 보내는 지시 문서(`WORK_ORDER.md:3`, `:19`의 브랜치 지시)가 스킬과 함께 배포됩니다. 스킬 본체를 하위 폴더로 분리하는 것을 권합니다.
- R8. 근거 주석이 없는 상수: `DEFAULT_TIMEOUT=180`·`TIMEOUT_PER_MB=30`(`hwp_com.py:145-146`), `SPARSE_SHARE=0.4`(`:154`), `WIDTH_TOL=30`(`hwpx_edit.py:104`), 3회 재시도·3초 대기(`hwp_com.py:496-498`). 근거는 문서에 있으니 코드에 한 줄 주석으로 옮기면 됩니다.
- R9. `without-hangul.md`의 외부 프로젝트 목록에 금방 낡을 정보("v1.1.11", "PRs target devel", "30 hwpctl-compatible actions")가 있고, Claude의 작업에 필요하지도 않습니다. 날짜를 적은 라이선스 확인 기록은 괜찮습니다.
- R10. Boundary 섹션은 "mechanics only"라고 하는데 `report-conventions.md`는 한국어 조사 규칙입니다. 필요성은 현장에서 확인됐으니 범위 문구만 맞추면 됩니다.

## 잘 된 점 (유지)

- 자유도 배분: 깨지기 쉬운 작업은 정확한 명령으로 고정했고, 서식 작업은 레시피와 세션 도우미로 여지를 남겼습니다.
- `replace-batch`는 문서의 plan-validate-execute 패턴 그대로입니다. 횟수와 범위를 적은 TSV를 먼저 검증하고, 하나라도 어긋나면 아무것도 쓰지 않습니다.
- 모든 편집이 임시 파일 → 다시 열기 → 검증 → 원자적 교체로 진행되고, 실패하면 기존 결과 파일을 그대로 둡니다. BinData 오판정 때도 파일을 쓰지 않아 안전한 쪽으로 실패했습니다.
- 실제 사용 → 피드백 → 작업 지시서 → 수락 테스트로 이어지는 반복 루프가 있습니다.
- 참조 깊이 1단계, 설명적인 파일 이름, 실행할 것과 import할 것의 구분, 문서 텍스트를 지시로 따르지 않는 보안 규칙, 배포용 문서 보호를 우회하지 않는 원칙.

## 권장 순서

1. description 교체 (R2)
2. SKILL.md 재구성 (R1, R3, R4): 목표 약 120~150줄, 12~15K자
   - 남길 것: 시작 판단(`probe` → 확장자 → 명령 또는 레퍼런스), 작업 체크리스트, 경로별로 묶은 명령 표, 지켜야 할 규칙, 레퍼런스 안내
   - 옮길 것: 옵션 세부 설명 → `references/commands.md`, COM 버그·세션 수명주기·단위 → `control-recipes.md`, 설치 안내 → README, selftest 이력 → CHANGELOG
3. 레퍼런스 목차 추가와 보완 (R5)
4. 평가 3개를 만들어 여러 모델로 실행 (R6)
5. `dev/` 분리, 상수 주석, 외부 정보·범위 문구 정리 (R7~R10)

현장 피드백과 합친 순서는 [../BACKLOG.md](../BACKLOG.md)에 있습니다.

## 측정 방법

- 글자·단어 수: frontmatter를 뺀 SKILL.md 본문을 Python으로 셈
- 크기 이력: `git log -- SKILL.md`의 각 커밋에서 `wc -l`, `wc -m`
- 기준 커밋 상태: `git show 1d38747:SKILL.md`
- 목차·링크 깊이: 레퍼런스의 `##` 제목과 `## Contents` 항목 대조, SKILL.md와 레퍼런스의 링크 추출
