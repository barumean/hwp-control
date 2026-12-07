# hwp-control

한컴 한글 HWP/HWPX 문서를 AI 코딩 에이전트(Codex CLI, Claude Code 등)가 안전하게 제어·검증하기 위한 스킬입니다.

- **하이브리드 접근**: Windows COM 자동화(한글 엔진 직접 제어) + 한글 없이 HWPX XML 직접 편집
- **자체 완결형**: 폴더 하나만 복사하면 어느 머신·어느 작업 디렉터리에서든 동작 (외부 저장소 의존 없음)
- **검증 우선**: 모든 편집은 저장본을 다시 열어 확인하기 전까지 성공으로 간주하지 않음
- **번들 스크립트**: 셀별 텍스트/병합 형상 비교, 숫자 섹션 순서, manifest/spine 검증, HWP 바이너리 텍스트 추출, 셀 치환·표 너비 단발성 편집(검증 내장)

## 요구 사항

| 작업 경로 | 필요한 것 |
|---|---|
| COM 제어 (한글을 띄워 편집·서식·표 구조) | Windows + 한컴 한글(2010~2022, NEO) + `pip install pyhwpx` (`pywin32` 자동 설치) |
| HWPX 편집·검증 (한글 불필요) | Python 3.9+ — 표준 라이브러리만 사용 |
| HWP 텍스트 추출 (한글 불필요) | Python 3.9+ + `pip install olefile` |

실측 검증 환경: Hancom Office NEO 9.6.1 / pyhwpx 1.7.2. 다른 버전에서는 `hasattr`로 API 존재를 먼저 확인하고 저장 결과 검증으로 판정하세요. 버전별 호환성은 [SKILL.md](SKILL.md)의 Version compatibility 참고.

## 설치

```powershell
# Codex CLI
git clone https://github.com/<your-account>/hwp-control "$env:USERPROFILE\.codex\skills\hwp-control"

# Claude Code
git clone https://github.com/<your-account>/hwp-control "$env:USERPROFILE\.claude\skills\hwp-control"
```

git 없이 폴더를 복사해도 됩니다. Mac/Linux에서는 한글 없는 경로(번들 스크립트, HWPX XML 편집)만 사용할 수 있습니다.

## 사용법

에이전트에게 자연어로 요청하면 스킬이 자동 트리거됩니다:

- "이 HWPX의 첫 번째 표를 150mm로 맞추고 텍스트·병합이 보존됐는지 검증해줘"
- "이 표 셀의 'Draft'만 'Final'로 바꿔줘. 본문의 다른 'Draft'는 그대로 둬"
- "이 HWP에서 섹션 순서대로 텍스트를 추출해줘"

스크립트를 직접 실행할 수도 있습니다 (아무 작업 디렉터리에서나):

```
python scripts/hwpx_check.py text     FILE.hwpx      # 혼합 콘텐츠 텍스트 (줄바꿈·탭 보존)
python scripts/hwpx_check.py sections FILE.hwpx      # 숫자 섹션 순서 (section2 < section10)
python scripts/hwpx_check.py tables   FILE.hwpx      # 표/셀 주소·병합 형상·셀별 텍스트
python scripts/hwpx_check.py compare  BEFORE.hwpx AFTER.hwpx   # 변경 감지 시 exit 1
python scripts/hwpx_check.py manifest FILE.hwpx      # manifest/spine 구조 검증
python scripts/hwp_text.py FILE.hwp --out out.txt    # HWP 5.0 텍스트 추출 + UTF-8 왕복 검증
python scripts/hwpx_edit.py replace FILE.hwpx --cell 0:0:0 Draft Final  # 대상 셀만 치환 + 자동 검증
python scripts/hwpx_edit.py width   FILE.hwpx --table 0 --mm 150        # 표 너비 조절 + 자동 검증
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
  hwpx_edit.py                  단발성 셀 치환/표 너비 편집 + 검증 (표준 라이브러리만)
```

## 참고 프로젝트

이 스킬은 아래 프로젝트들과 한컴 공식 자동화 문서를 참고해 작성했습니다. 라이선스 조건은 [NOTICE.md](NOTICE.md)를 확인하세요.

- [jkf87/hwp-mcp](https://github.com/jkf87/hwp-mcp) — HWP MCP 서버 (COM 편집 레시피 참고)
- [Canine89/hwpxskill](https://github.com/Canine89/hwpxskill) — HWPX XML 편집 스킬 (직접 편집 규칙 참고)
- [edwardkim/rhwp](https://github.com/edwardkim/rhwp) — Rust/WASM HWP 뷰어·에디터 (MIT)
- [neolord0/hwplib](https://github.com/neolord0/hwplib) — Java HWP 라이브러리 (Apache-2.0)
- [chrisryugj/kordoc](https://github.com/chrisryugj/kordoc) — 한국 공문서 변환 라이브러리·CLI·MCP (MIT)

## 라이선스

MIT — [LICENSE](LICENSE) 참고. 참고 프로젝트의 라이선스 조건은 [NOTICE.md](NOTICE.md) 참고.
