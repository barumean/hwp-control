# 현장 피드백: `rebuild`의 BinData 오판정

- 접수: 2026-12-18, 실제 문서에 스킬을 쓴 뒤 받은 피드백
- 대상 버전: 1.1.0 (`hwp-control-main`)
- 상태: 현장에서는 다른 사본의 `scripts/hwpx_check.py`를 고쳐 해결했습니다. 이 저장소에는 1.1.1에서 같은 설계로 다시 구현했습니다(7절). 2차 실측과 그 뒤의 수정은 8절에 있습니다. 5절은 1.1.0 기준으로 쓴 기록입니다.
- 관련 문서: [best-practices-review.md](best-practices-review.md)의 R6, 합친 우선순위 [../BACKLOG.md](../BACKLOG.md)

1~4절은 받은 내용을 그대로 옮겼습니다. 3절의 의견 번호 앞에 B만 붙였습니다. 5절부터는 이 저장소 코드와 대조하고 재현한 결과입니다.

## 1. 수정한 이유

- 무수정인데도 "BinData 변경 16·추가 6·삭제 6", 모두 28건으로 실패했고 파일을 쓰지 않았습니다. 그 세션은 convert 후 본문·표·그림 해시를 따로 대조하는 방식으로 우회했습니다.
- 원인은 검사가 틀린 것이었습니다. 한글이 저장하면서 BinData 이름을 다시 매기는데, hwpx_check.py의 `verify_edit`가 이름끼리 비교했습니다. 실제로는 BinData 24개의 내용이 모두 같았고, 그림 45개도 그대로였습니다.

## 2. 바꾼 범위

- scripts/hwpx_check.py 한 파일입니다(49줄 추가, 7줄 삭제).
- BinData를 이름 대신 내용으로 비교합니다. 그림·OLE 개체마다 원래 보이던 내용이 사라지면 실패합니다.
- 같은 폴더의 `hwp-control-main`(1.1.0)은 건드리지 않았습니다. 이 수정은 거기에 반영되어 있지 않습니다.
- 원본 문서는 임시 폴더의 복사본으로만 썼고, 해시도 그대로입니다.
- 무수정 파일의 실제 `rebuild`와 `selftest` 42/42가 통과했고, 기존 오프라인 테스트도 64 통과했습니다. 그림 내용 변경·누락·맞바꿈·참조 바꿈·삭제는 계속 실패합니다. 그림을 복제해 새 그림을 넣는 정상 편집은 통과합니다.

## 3. 스킬 수정 의견 (중요한 순)

1. **B1** 회귀 테스트: `selftest` 샘플 문서에는 그림이 없어서 버그가 있어도 42/42였습니다. 변경 기록에도 `rebuild`의 한글 열기·저장·비교 흐름은 "정적으로만 검증"했다고 적혀 있습니다. 한글 없이 도는 dev/improvements/verify_improvements.py에 "이름만 바뀌면 통과, 내용이 바뀌면 실패" 검사를 넣고, 가능하면 `selftest` 샘플에 그림 1개를 넣기를 권합니다.
2. **B2** `CHANGELOG.md` 기록: 버전을 올리면 `VERSION`과 `## [버전]` 항목을 같이 맞춰야 테스트(W02.a)가 통과합니다.
3. **B3** `identical_problems` 보완: 주석은 BinData를 비교한다고 하지만 개수만 비교합니다. 외부에서 새로 넣은 그림이 한글 저장 중에 바뀌어도 못 잡습니다. 내용 비교를 넣기 전에, 그림을 추가한 실제 문서에서 한글이 재인코딩하지 않는지 먼저 봐야 합니다.
4. **B4** 동시 실행 오류: 다른 세션이 한글을 쓰던 중 한글을 띄우기도 전에 `WinError 32`(파이썬 COM 캐시 파일 충돌)로 한 번 실패했고, 재실행하니 통과했습니다. pyhwpx를 불러오는 단계로 보이며 기존 재시도 루프 밖입니다. 재시도를 넣거나 동시 실행을 피하라고 문서에 적는 편이 좋습니다.
5. **B5** 문서 한 줄: README·SKILL.md의 `rebuild` 설명에 "BinData는 이름이 아니라 내용으로 비교한다"를 추가합니다.

## 4. 한계

- 한글로 확인한 것은 이 문서 1건(그림 45개, PNG·BMP)뿐입니다.
- OLE 개체, 머리말·바탕쪽 그림, 셀 배경 그림이 있는 문서는 돌려 보지 않았습니다.
- 그림을 일부러 바꾼 파일을 한글로 끝까지 돌려 보는 것도 하지 않았습니다. 그 경우는 오프라인 변형으로만 확인했습니다.
- `instid`가 없는 개체는 개체별 확인에서 빠지고 내용 비교만 적용됩니다. 한글이 만든 HWPX에는 항상 있습니다.

## 5. 이 저장소 코드와 대조한 결과 (커밋 `c92a06d`)

| 피드백 | 확인 | 위치 |
|---|---|---|
| `verify_edit`가 BinData를 이름끼리 비교 | 맞습니다. `bindata_bytes`가 `{항목 이름: CRC32}`를 만들고, 같은 이름의 CRC가 다르면 "content changed", 새 이름은 "added", 사라진 이름은 "removed"로 실패시킵니다. | `scripts/hwpx_check.py:681-685`, `:963-972` |
| 수정이 이 저장소에 없음 | 맞습니다. 위 코드가 그대로 있습니다. | 같은 곳 |
| `identical_problems`는 BinData 개수만 비교 | 맞습니다. docstring은 BinData를 비교한다고 하지만, 실제로는 개체 목록(`object_inventory`)의 `bindata` 개수만 봅니다. | `scripts/hwpx_check.py:995-1006`, `:581`, `:619-620` |
| `selftest` 샘플에 그림이 없음 | 맞습니다. `build_sample`에 그림을 넣는 단계가 없습니다. | `scripts/hwp_com.py:1803` |
| `rebuild`는 "정적으로만 검증" | 맞습니다. W15 `rebuild`가 partial로 적혀 있고, 뒤의 실측 기록은 그림 없는 `selftest` 결과입니다. | `CHANGELOG.md:61`, `:70-79` |
| W02.a는 `VERSION`과 같은 `## [버전]` 항목을 요구 | 맞습니다. | `dev/improvements/verify_improvements.py:644-653` |
| pyhwpx 불러오기가 재시도 루프 밖 | 맞습니다. `from pyhwpx import Hwp`는 3회 재시도 루프보다 앞에 있고 `ImportError`만 잡습니다. `PermissionError`(WinError 32)는 `main`의 일반 예외 처리로 가서 `ERROR: PermissionError: …`, 종료 코드 2로 끝납니다. | `scripts/hwp_com.py:486-489`, `:496-503` |
| 오프라인 테스트 64 통과 | 이 저장소에서도 같습니다(`pass=64 fail=0 skip=1`). 버그가 있는 채로 모두 통과합니다. SKIP 1개는 `--live`에서만 도는 W60.a입니다. | `verify_improvements.py` 실행 결과 |

### 오프라인 재현

`verify_improvements.py --keep`이 만드는 픽스처(`fixture_보고서.hwpx`)를 썼습니다. 그림 3개가 BinData 2개(`image1.png`, `image2.png`)를 참조합니다. BinData 파일 이름과 `Contents/content.hpf`의 href만 바꿔, 모든 그림이 같은 이미지를 가리키는 사본을 만들고 `hwpx_check.py verify-edit 원본 사본`을 돌렸습니다.

| 사본 | 결과 | 판정 |
|---|---|---|
| 두 이름을 맞바꿈 (내용 같음) | `FAIL bindata=diff`: image1, image2 "content changed" | 오판정 |
| 새 이름으로 다시 매김 (image1 → image3, image2 → image1, 내용 같음) | `FAIL bindata=diff`: image1 "content changed", image3 "added", image2 "removed" | 오판정. 현장 보고의 "변경·추가·삭제" 조합과 같음 |
| 그림 하나의 내용을 실제로 바꿈 | `FAIL bindata=diff`: image2 "content changed" | 맞는 판정 |

두 번째 사본의 BinData 내용 집합(이름을 빼고 본 CRC 목록)은 원본과 같습니다. 이 세 경우를 그대로 B1의 회귀 검사로 쓸 수 있습니다.

### 영향 범위

- `verify_edit`를 부르는 곳은 두 군데입니다. `hwpx_check.py verify-edit`(`:1276`)와 `hwp_com.py rebuild`(`:1685`)입니다.
- `rebuild`는 원본과 결과를 모두 한글이 내보낸 HWPX로 바꿔 비교합니다. 그래서 한글이 BinData 이름을 다시 매기는 문서(그림이 있는 문서)는 고친 곳이 없어도 실패할 수 있습니다.
- `verify-edit`도 비교하는 두 파일이 서로 다른 한글 저장을 거쳤다면 같은 오판정이 날 수 있습니다. `hwpx_edit.py`로만 고친 파일은 BinData 이름이 그대로라 해당하지 않습니다.
- 다른 편집 명령은 영향이 없습니다. `hwpx_edit.py`의 개체 확인은 `bindata`를 빼고 셉니다(`hwpx_edit.py:446`의 `INVENTORY_TAGS`). `hwp_com.py`의 XML 경로(`cmd_xml`)는 표, 글, 쪽 나눔, 누름틀 목록, 쪽수만 비교합니다.
- 오판정은 안전한 쪽으로 났습니다. 검증 실패로 결과 파일을 쓰지 않았고 원본도 그대로였습니다. 대가는 작업이 막히고 수작업 우회가 필요했다는 점입니다.

## 6. 반영할 때 할 일

- [x] 같은 설계로 다시 구현했습니다(1.1.1, 7절). BinData는 내용(SHA-256)으로 비교하고, `instid`가 있는 개체별로 원래 보이던 내용이 남아 있는지 확인합니다. `instid`가 없는 개체는 내용 비교만 합니다.
- [x] `verify_improvements.py`에 회귀 검사 B01.a~c를 넣었습니다. 이름만 바뀜은 통과, 내용 변경·누락·맞바꿈·참조 바꿈·삭제는 실패, 그림을 복제해 새로 넣으면 통과입니다(B1).
- [x] `selftest` 샘플에 작은 그림 두 개를 넣고, `rebuild` 단계가 그 그림을 요구하게 했습니다(B1, 8절). 한글에서는 아직 돌려 보지 않았습니다.
- [ ] `identical_problems`: 그림을 넣은 실제 문서에서 한글이 저장할 때 그림을 다시 인코딩하는지 먼저 확인합니다. 그렇지 않으면 내용 비교를 넣습니다(B3). 1.1.1에서는 docstring만 실제 동작(개수 비교)에 맞췄습니다.
- [ ] pyhwpx 불러오기에 재시도를 넣거나(WinError 32), "한글 작업은 한 번에 하나만"을 문서에 적습니다(B4).
- [x] README와 SKILL.md의 `verify-edit`·`rebuild` 설명에 "BinData는 이름이 아니라 내용으로 비교"를 넣었습니다(B5).
- [x] `VERSION`을 1.1.1로 올리고 `CHANGELOG.md`에 `## [1.1.1]` 항목을 넣었습니다(B2).
- [ ] 확인 범위를 넓힙니다. OLE 개체, 머리말·바탕쪽 그림, 셀 배경 그림이 있는 문서와, 그림을 바꾼 파일의 한글 왕복을 확인합니다(4절).

## 7. 반영 결과 (1.1.1)

`scripts/hwpx_check.py`에 `bindata_contents`와 `bindata_check`를 더하고, `verify_edit`가 이를 쓰게 했습니다.

- 내용 비교: BinData 항목마다 SHA-256을 구해 서로 다른 내용의 집합을 비교합니다. 이름만 바뀌거나, 다시 매겨지거나, 같은 내용이 복제·병합된 경우는 통과하고 `NOTE`를 남깁니다. 내용이 사라지거나 새로 생기면 `--allow bindata=N`(서로 다른 내용 수의 변화)과 맞을 때만 통과합니다. 하나가 사라지면서 다른 하나가 생기면(그림 교체) 항상 실패합니다.
- 개체별 확인: 두 파일에 모두 있는 `instid`마다, 그 개체가 전에 보이던 내용을 지금도 보이는지 확인합니다. 그림, OLE 개체, 그림 채우기가 있는 도형이 해당합니다. 개체 안에 다른 `instid` 개체가 들어 있으면 그 개체는 따로 확인합니다.
- 메시지 예: `PROBLEM: pic instid=2002 in Contents/section0.xml shows other content: BinData/image2.png -> BinData/image1.png`

1.1.0과 비교한 결과입니다. 수락 테스트 픽스처로 만든 변형에 `verify-edit`를 돌렸습니다.

| 변형 | 1.1.0 | 1.1.1 |
|---|---|---|
| 이름만 맞바꿈, 다시 매김 (그림 같음) | FAIL (오판정) | OK + `NOTE` |
| 그림 내용 교체, BinData 누락 | FAIL | FAIL, 바뀐 그림의 `instid`를 알려 줌 |
| 두 그림의 내용을 맞바꿈 (매니페스트 href 교환) | **OK (놓침)** | FAIL |
| 그림이 다른 BinData를 가리키게 바꿈 | **OK (놓침)** | FAIL |
| 그림 삭제 | FAIL (개체 수) | FAIL (개체 수) |
| 같은 그림을 새 항목으로 복제, `--allow pic=1` | FAIL (`--allow bindata=1`도 필요했음) | OK |

- 수락 테스트: B01.a~c는 1.1.0 코드에서 셋 다 실패하고 1.1.1에서 통과합니다. 전체는 pass=67 fail=0 skip=1입니다(W60.a는 `--live` 전용).
- 경계 사례: 매니페스트에 없는 항목을 가리키는 그림은 `image9 (no manifest item)`으로 실패합니다. 10MB 항목 4개를 다시 매긴 40MB 패키지는 0.1초 만에 통과했습니다.
- 한글에서는 이번 구현을 돌려 보지 않았습니다. 현장 수정본(같은 설계, 다른 구현)이 무수정 45그림 문서의 `rebuild`와 `selftest` 42/42를 통과한 기록이 있습니다.

## 8. 2차 실측 (2026-12-18)

받은 내용을 요약합니다.

- `rebuild` 5건 중 4건이 `OK`였고, `NOTE`는 없었습니다. 안내(고친 곳이 없으면 `OK`와 `NOTE`)와 달랐습니다. 코드상 `rebuild`의 `NOTE`는 쪽수가 바뀔 때뿐이라고 보았습니다(`hwp_com.py:923`).
- `보고자료양식`은 실패했습니다. 한글이 HWPX→HWP→HWPX를 거치며 `image2.jpg`와 `image3.jpg`의 이름만 맞바꿨고, 크기와 내용은 같았습니다. `verify-edit`가 이름 기준으로 비교한다고 보았습니다(`hwpx_check.py:681`, `:963`). 한글 없이 `verify-edit`만 돌려도 같았습니다.
- `--out`의 폴더가 없으면 `Hangul did not write … (save_as returned False)`, 종료 코드 2로 끝났습니다. 폴더를 만들자 통과했습니다.

대조 결과입니다.

- 인용한 `hwpx_check.py:681`(`def bindata_bytes`)과 `:963`(이름 기준 비교)은 1.1.0 코드입니다. 1.1.1에서는 같은 줄에 다른 코드가 있고, `main`은 아직 1.1.0(`c92a06d`)입니다. 그래서 이번 실측은 1.1.0으로 돌았다고 봅니다. `보고자료양식`의 실패와 `NOTE`가 없던 것 모두 1.1.0의 동작입니다.
- `NOTE` 안내는 틀렸습니다. 1.1.1의 BinData `NOTE`는 한글이 항목 이름을 바꾼 문서에서만 나옵니다. 이름이 그대로인 문서는 `OK`만 나오는 것이 맞습니다. 쪽수 `NOTE`(`hwp_com.py:923`의 `page_note`)는 별개입니다. 1.1.1의 `rebuild`는 `verify-edit`의 `NOTE` 줄도 출력합니다.
- `보고자료양식`과 같은 경우(이름이 맞바뀌고, 항목 id는 이름에 남고, 그림 참조가 따라 바뀜)를 B01.a에 넣었습니다. 1.1.0은 실패하고 1.1.1은 `NOTE`와 함께 통과합니다.

이번에 더 고친 것입니다.

- 개체별 확인의 보완: 저장 과정에서 `instid`가 다른 개체로 다시 매겨지면, 그림은 그대로인데도 "shows other content"로 실패할 수 있었습니다. 이제 문서 순서대로 본 그림 위치마다 같은 내용이면 `NOTE`로 바꿉니다. 맞바꿈과 참조 바꿈은 위치별 내용이 달라지므로 계속 실패합니다(B01.b). 직전 1.1.1(`6675db7`)은 이 경우에 실패했습니다(B01.a의 `instids reassigned`).
- `--out`의 폴더가 없을 때: `hwp_com.py`와 `hwpx_edit.py` 모두 작업을 시작하기 전에 `output folder does not exist: …`와 종료 코드 2로 멈춥니다. 폴더는 만들지 않습니다(B02.a). 같은 상황에서 `hwpx_edit.py`는 편집을 끝낸 뒤 traceback(종료 코드 1)으로 끝났습니다.
- `--log`의 폴더가 없을 때: 전에는 시작하자마자 traceback으로 끝나서 `RESULT` 줄도 완료 파일도 남지 않았습니다. 이제 `--done-file`처럼 폴더를 만듭니다. 파일을 열 수 없으면 종료 코드 2, `RESULT` 줄, 완료 파일을 남깁니다(B02.b).
- `selftest` 샘플: 표 다음 단락에 8×8 픽셀 PNG 두 개(빨강, 파랑)를 넣습니다. `rebuild` 단계는 샘플 HWPX에 BinData가 둘 이상일 때만 통과합니다. 그래서 그림 넣기가 실패해도 조용히 넘어가지 않습니다. 단계 수는 42개 그대로입니다.

오프라인 수락 테스트는 pass=69 fail=0 skip=1입니다. 새 점검(B01.a의 두 변형, B02.a, B02.b)은 직전 커밋에서 모두 실패합니다.
