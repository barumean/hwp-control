# 참고 프로젝트 및 라이선스 고지

이 저장소의 레시피와 문서는 아래 프로젝트들과 한컴 공식 개발자 문서(https://developer.hancom.com/hwpautomation)를 참고해 작성했습니다.

| 프로젝트 | 라이선스 (확인일: 2026-12-07) | 참고 내용 |
|---|---|---|
| [jkf87/hwp-mcp](https://github.com/jkf87/hwp-mcp) | 라이선스 미지정 | COM 텍스트/표/그림/누름틀 편집 레시피 |
| [Canine89/hwpxskill](https://github.com/Canine89/hwpxskill) | 라이선스 미지정 | HWPX XML 직접 편집 규칙 (혼합 콘텐츠, linesegarray 등) |
| [edwardkim/rhwp](https://github.com/edwardkim/rhwp) | MIT | 한글 없는 HWP/HWPX 처리 경로 |
| [neolord0/hwplib](https://github.com/neolord0/hwplib) | Apache-2.0 | HWP 5.0 바이너리 구조 이해 |
| [chrisryugj/kordoc](https://github.com/chrisryugj/kordoc) | MIT | 문서 변환·편집 경로 |

## 중요: 라이선스 미지정 프로젝트 관련

hwp-mcp와 hwpxskill은 확인 시점에 라이선스가 선언되어 있지 않았습니다(기본적으로 저작권자 권리 유보). 이 저장소의 해당 참고 내용은 공개 COM API와 HWPML 2.x 규격에 대한 지식을 바탕으로 재구성하고, Hancom Office NEO에서 직접 실측 검증한 동작을 기록한 것입니다.

원 프로젝트의 코드 스니펫을 그대로 포함해 재배포하려면 원 저작자의 허락이 필요합니다. 공개 배포 전 다음 중 하나를 권장합니다:

1. 원 저작자에게 라이선스 추가 또는 사용 허락 요청
2. 의심되는 스니펫을 독립적으로 작성한 구현으로 교체

## bundled scripts

`scripts/hwpx_check.py`와 `scripts/hwp_text.py`는 이 저장소를 위해 독립적으로 작성한 코드이며, HWP 5.0 파일 형식의 공개된 구조(OLE 컨테이너, zlib 압축, UTF-16LE 텍스트 레코드)와 HWPML 2.x 공개 규격을 따릅니다.
