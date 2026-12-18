# 2차 개선 후보

- 정리일: 2026-12-18
- 기준: 1.1.0, 커밋 `c92a06d` (근거 열의 줄 번호도 이 커밋 기준)
- 갱신: 1~3, 5번 일부 또는 전부와 2차 실측의 출력 폴더 문제(11번)를 1.1.1에 반영 (2026-12-18, 상태 열). 1.1.1은 아직 이 브랜치에만 있고 `main`은 1.1.0입니다.
- 입력:
  - B = [feedback/field-feedback-bindata.md](feedback/field-feedback-bindata.md): 현장 피드백, B1~B5
  - R = [feedback/best-practices-review.md](feedback/best-practices-review.md): best practices 검토, R1~R10
- 작업 지시서가 아니라, 다음 작업 지시서를 쓰기 전에 순서를 정해 둔 목록입니다.

순서 원칙: 잘못된 판정을 먼저 고치고, 재발을 막는 테스트를 같이 넣습니다. 그다음 스킬이 잘 찾히고 바르게 쓰이도록 구조를 고치고, 마지막에 문서와 정리 작업을 합니다. 구조를 고치기 전에 평가를 먼저 만들어 전후를 비교합니다(best practices의 "Build evaluations first").

| 순서 | 항목 | 출처 | 근거 | 비고 | 상태 |
|---|---|---|---|---|---|
| 1 | `verify_edit`: BinData를 이름 대신 내용으로 비교하고, 그림·OLE 개체별로 내용이 남아 있는지 확인 | B 1~2절 | `scripts/hwpx_check.py:681-685`, `:963-972` | 현장 수정본(49줄 추가·7줄 삭제)을 받거나 같은 설계로 다시 구현 | 완료 (1.1.1, 다시 구현; `instid` 재지정 보완은 B 8절). 2차 실측은 1.1.0으로 돌아 1.1.1 실측은 아직 |
| 2 | 회귀 검사: 이름만 바뀜은 통과, 내용 변경·누락·맞바꿈·참조 바꿈·삭제는 실패, 그림 복제 추가는 통과. `selftest` 샘플에 그림 1개 | B1, R6 | `verify_improvements.py`, `scripts/hwp_com.py:1803` | 1과 같은 커밋. 재현 사례는 B 5절 | 완료: B01.a~c, `selftest` 샘플 그림 두 개. `selftest` 실측은 아직 |
| 3 | `identical_problems`: 내용 비교를 넣거나 docstring을 실제 동작에 맞춤 | B3 | `scripts/hwpx_check.py:995-1006` | 한글이 그림을 다시 인코딩하는지 먼저 확인 | 일부: docstring만 맞춤 |
| 4 | pyhwpx 불러오기 재시도(WinError 32), 또는 동시 실행 금지를 문서에 명시 | B4 | `scripts/hwp_com.py:486-489` | | 남음 |
| 5 | 1.1.1 릴리스: `VERSION`, `CHANGELOG.md`, README·SKILL.md의 `rebuild` 설명("BinData는 내용으로 비교") | B2, B5 | `verify_improvements.py:644-653`(W02.a) | | 완료 (1.1.1) |
| 6 | Claude 행동 평가 3개 이상, Haiku·Sonnet·Opus로 실행 | R6 | | 7~8의 효과를 재는 기준 | 남음 |
| 7 | description 교체 | R2 | `SKILL.md:3` | 제안 문안은 R2 | 남음 |
| 8 | SKILL.md 재구성: 작업 체크리스트, 경로별 명령 표, 중복·낡은 표 정리 | R1, R3, R4 | `SKILL.md` 전체 | 목표 약 120~150줄, 12~15K자 | 남음 |
| 9 | 레퍼런스 목차(`hwpx-xml-editing.md` 추가, `content-editing.md` 보완), 필요한 파일은 통째로 읽도록 안내 | R5 | | | 남음 |
| 10 | `dev/` 분리, 상수 주석, 외부 프로젝트 정보, Boundary 문구 | R7~R10 | | | 남음 |
| 11 | `--out`의 폴더가 없을 때 바로 종료 코드 2와 정확한 메시지, `--log`의 폴더 처리 | B 8절 (2차 실측) | `scripts/hwp_com.py` `resolve_paths`, `main`; `scripts/hwpx_edit.py` `run` | 한글을 띄우기 전에 멈춤 | 완료 (1.1.1, B02.a~b) |
