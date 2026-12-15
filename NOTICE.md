# 참고 프로젝트 및 라이선스 고지

이 저장소는 MIT 라이선스로 배포합니다([LICENSE](LICENSE)). 레시피와 문서는 아래 프로젝트와 한컴 공식 문서([HWP 자동화](https://developer.hancom.com/hwpautomation), 한글 문서 파일 형식 5.0)를 참고해 작성했습니다. 아래 프로젝트에서 옮겨 고쳐 쓴 부분은 표의 마지막 칸에 적었습니다.

라이선스는 2026-12-15에 각 저장소에서 직접 확인한 내용입니다. 이후 바뀔 수 있으니 코드를 가져다 쓰기 전에 다시 확인하세요.

| 프로젝트 | 라이선스 | 확인 근거 | 이 저장소에서 쓴 곳 |
|---|---|---|---|
| [jkf87/hwp-mcp](https://github.com/jkf87/hwp-mcp) | MIT | README와 `pyproject.toml`에 MIT로 적혀 있음. LICENSE 파일과 저작권 표시 줄은 없음 | `scripts/hwp_text.py`(`src/tools/hwp_reader.py`를 바탕으로 고쳐 씀), `references/without-hangul.md`의 HWP 바이너리 읽기 레시피, `references/content-editing.md`(`src/tools/hwp_controller.py`의 COM 편집 방법을 정리) |
| [Canine89/hwpxskill](https://github.com/Canine89/hwpxskill) | 표시 없음 | LICENSE 파일이 없고 README·SKILL.md에도 라이선스 문구가 없음 | `references/hwpx-xml-editing.md`의 편집 규칙과 검증 항목(혼합 콘텐츠, linesegarray, ZIP 쓰기)을 참고해 다시 씀. 코드 대조 결과는 아래 "hwpxskill" 항목 |
| [edwardkim/rhwp](https://github.com/edwardkim/rhwp) | MIT | LICENSE: Copyright (c) 2025-2026 Edward Kim | 소개와 링크만(`references/without-hangul.md`). 코드 없음 |
| [neolord0/hwplib](https://github.com/neolord0/hwplib) | Apache-2.0 | `license.txt`, README | 소개와 링크만. 코드 없음 |
| [chrisryugj/kordoc](https://github.com/chrisryugj/kordoc) | MIT | LICENSE: Copyright (c) 2026 chrisryugj | 소개와 링크만. 코드 없음 |

## 번들 스크립트의 출처

| 파일 | 출처 |
|---|---|
| `scripts/hwp_text.py` | hwp-mcp(MIT)의 `src/tools/hwp_reader.py`를 바탕으로 고쳐 쓴 코드입니다. HWP 5.0 파일 형식의 공개된 구조(OLE 컨테이너, zlib 압축, UTF-16LE 텍스트 레코드)를 따릅니다. `--structure`(레코드의 단계로 표 칸·캡션·머리말 등을 구분)는 같은 공개 구조를 보고 이 저장소에서 새로 작성했습니다. 시험에는 hwplib의 샘플 HWP 파일을 입력으로만 썼고, 그 파일과 코드는 이 저장소에 들어 있지 않습니다. |
| `scripts/hwpx_check.py`, `scripts/hwpx_edit.py` | 이 저장소에서 새로 작성했습니다. 표준 라이브러리만 쓰고, HWPX(OWPML) 공개 규격의 요소 이름을 따릅니다. |
| `scripts/hwp_com.py` | 이 저장소에서 새로 작성했습니다. `pyhwpx`를 설치된 라이브러리로 불러 쓰며 그 코드를 담고 있지 않습니다. |

## 알아둘 점

### hwp-mcp (MIT 표기, LICENSE 파일 없음)

MIT 라이선스는 사본에 저작권 표시와 허가 문구를 함께 두도록 요구합니다. hwp-mcp 저장소에는 LICENSE 파일과 저작권 표시 줄이 없어서 옮겨 적을 원문이 없습니다. 그래서 이 저장소는 출처(저장소 주소와 파일 경로)와 라이선스 이름을 위 표와 해당 파일 머리말에 적는 것으로 표시합니다. 원 저장소에 LICENSE 파일이 생기면 그 저작권 표시를 이 문서에 옮겨 적으세요.

### hwpxskill (라이선스 표시 없음)

라이선스가 없는 저장소의 코드는 저작권자가 권리를 모두 갖고 있는 것으로 봅니다. 이 저장소에는 hwpxskill의 파일이 들어 있지 않고, `references/hwpx-xml-editing.md`는 그 프로젝트가 정리한 편집 규칙을 참고해 새로 쓴 문서입니다.

2026-12-15에 아래 두 가지를 hwpxskill 저장소와 대조했습니다.

- `references/hwpx-xml-editing.md`의 코드 조각 3개(네임스페이스 등록, linesegarray 제거, ZIP 다시 쓰기): hwpxskill의 `SKILL.md`, `scripts/edit_hwpx.py`, `finalize_hwpx.py`, `fix_namespaces.py`, `page_guard.py`, `build_hwpx.py`, `office/pack.py`와 대조
- `scripts/hwpx_check.py`의 함수 이름과 처리 방식: hwpxskill의 `scripts/text_extract.py`, `validate.py`와 대조

같은 코드는 없었습니다. 같은 일을 하는 코드는 있지만 구현이 다릅니다. hwpxskill은 lxml과 정규식을 쓰고 ZIP은 압축된 바이트를 그대로 옮겨 쓰며, 이 저장소는 표준 라이브러리의 ElementTree와 `ZipInfo` 재사용을 씁니다. `hwpx_check.py`의 함수 이름은 hwpxskill의 `text_extract.py`, `validate.py`에 하나도 나오지 않고, 섹션 순서를 정하는 방식(숫자 순서·spine)과 검사 항목(spine 확인)도 다릅니다.

hwpxskill의 나머지 파일(`content_guard.py`, `hwpx_slots.py`, `analyze_template.py`, `create_document.py`, `gonmun_lint.py`, `tests/`, `references/`, `templates/`)은 대조하지 않았습니다.

hwpxskill의 코드를 직접 가져다 쓰려면 원 저작자의 허락이 필요합니다. 이 문서는 확인한 사실을 적은 것이며 법률 자문이 아닙니다.

## 실행할 때 필요한 외부 패키지

저장소에 포함하지 않고 `pip`로 설치해 쓰는 패키지입니다(PyPI 기준, 2026-12-15 확인).

| 패키지 | 쓰는 곳 | 라이선스 |
|---|---|---|
| [pyhwpx](https://pypi.org/project/pyhwpx/) 1.7.2 | `scripts/hwp_com.py` | 패키지에 MIT 형식의 `license.txt`가 들어 있음(PyPI 메타데이터에는 라이선스 표기 없음) |
| [pywin32](https://pypi.org/project/pywin32/) | pyhwpx가 사용 | PSF |
| [olefile](https://pypi.org/project/olefile/) | `scripts/hwp_text.py`, `scripts/hwp_com.py`(암호·배포용 문서 확인) | BSD |
