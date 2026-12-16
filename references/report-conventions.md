# Korean report conventions

Conventions for Korean report text produced or checked with this skill: caption numbers in front of a reference, and the particle (조사) that follows a number or unit. Use it when writing body text that cites a caption (`<그림 4.4.5>는`), a percentage, a count, or a date.

## Contents

- [Caption numbering](#caption-numbering)
- [Particle rule](#particle-rule)
- [Digit readings](#digit-readings)
- [Place words](#place-words)
- [Units](#units)
- [Worked examples](#worked-examples)

## Caption numbering

- A caption number is `chapter.section.number` (for example `4.4.5`), built from a typed prefix (`그림`, `표`, `수식`, `사진`) followed by an automatic number (`autoNum`).
- Each section restarts its own sequence with a `newNum` per section, so the number after the prefix is the number within that section.
- The checks `captions` and `refs` (see [SKILL.md](../SKILL.md)) compare the number written in a body reference with the caption key. A reference whose number does not match a caption is reported as missing.
- Particles are chosen from the spoken reading of the whole reference, so the rule below applies to the number inside `< >` as well: `<그림 4.4.5>는` (reads 사점사점오 → 오 → no 받침 → 는).

## Particle rule

The particle after a number or unit depends on the **spoken reading of its last syllable**, not on how the digit is written.

| Last syllable | 받침 (final consonant) | Topic | Subject | Object | With | Means/direction |
|---|---|---|---|---|---|---|
| none (open syllable) | no | 는 | 가 | 를 | 와 | 로 |
| ㄹ (`ㄹ` 받침) | yes, ㄹ only | 은 | 이 | 을 | 과 | **로** |
| other 받침 (ㄱ, ㄴ, ㅁ, ㅂ, ㅇ, …) | yes | 은 | 이 | 을 | 과 | 으로 |

Rules to apply:

- **Pairs**: `은/는`, `이/가`, `을/를`, `와/과`, `으로/로`. Pick the first form when the reading ends in a 받침 and the second when it does not.
- **ㄹ받침 takes `로`, not `으로`**: `1일로`, `7월로`, `8월로`. ㄹ is the only 받침 that drops the `으`.
- ㄹ받침 still takes `을`, `은`, `과` (`일을`, `월은`, `팔과`); only `으로` becomes `로`.
- Other 받침 keep `으로`: `1층으로` (층 ends in ㅇ), `6명으로`, `5kg으로`.
- Check the reading of the unit, not the symbol: `10%` is read 십 퍼센트 (last syllable `트`, no 받침) → `10%를`.
- For a decimal number, the last digit read is the last one written: `3.1` reads 삼점일 (ㄹ) → `3.1을`; `2.0` reads 이점영 (ㅇ) → `2.0은`.

## Digit readings

Last-digit reading and the 받침 it leaves on the number:

| Digit | Reading | 받침 | Form after it |
|---|---|---|---|
| 0 | 영 | ㅇ | 은 / 이 / 을 / 과 / 으로 |
| 1 | 일 | ㄹ | 은 / 이 / 을 / 과 / **로** |
| 2 | 이 | none | 는 / 가 / 를 / 와 / 로 |
| 3 | 삼 | ㅁ | 은 / 이 / 을 / 과 / 으로 |
| 4 | 사 | none | 는 / 가 / 를 / 와 / 로 |
| 5 | 오 | none | 는 / 가 / 를 / 와 / 로 |
| 6 | 육 | ㄱ | 은 / 이 / 을 / 과 / 으로 |
| 7 | 칠 | ㄹ | 은 / 이 / 을 / 과 / **로** |
| 8 | 팔 | ㄹ | 은 / 이 / 을 / 과 / **로** |
| 9 | 구 | none | 는 / 가 / 를 / 와 / 로 |

Note that `1` and `7` are both ㄹ-final, and `8` is ㄹ-final too. For these three digits, `로` is correct and `으로` is wrong.

## Place words

Place words are read as part of the number. The particle follows the last syllable of the place word, not the last digit.

| Place word | Reading | 받침 | Form after it |
|---|---|---|---|
| 십 (10) | 십 | ㅂ | 은 / 이 / 을 / 과 / 으로 |
| 백 (100) | 백 | ㄱ | 은 / 이 / 을 / 과 / 으로 |
| 천 (1,000) | 천 | ㄴ | 은 / 이 / 을 / 과 / 으로 |
| 만 (10,000) | 만 | ㄴ | 은 / 이 / 을 / 과 / 으로 |

Examples of the rule: `10` reads 십 → `10을`; `100` reads 백 → `100을`; `1,000` reads 천 → `1,000은`; `20` reads 이십 → `20을`. But `105` reads 백오 (last syllable 오, no 받침) → `105를`.

## Units

Read each unit as it is spoken; the particle follows the last syllable of the reading.

| Unit | Reading | Last syllable 받침 | Form after it |
|---|---|---|---|
| % | 퍼센트 | 트: none | 는 / 가 / 를 / 와 / 로 |
| m | 미터 | 터: none | 는 / 가 / 를 / 와 / 로 |
| km | 킬로미터 | 터: none | 는 / 가 / 를 / 와 / 로 |
| kg | 킬로그램 | 램: ㅁ | 은 / 이 / 을 / 과 / 으로 |
| 원 | 원 | ㄴ | 은 / 이 / 을 / 과 / 으로 |
| 개 | 개 | none | 는 / 가 / 를 / 와 / 로 |
| 명 | 명 | ㅇ | 은 / 이 / 을 / 과 / 으로 |
| 년 | 년 | ㄴ | 은 / 이 / 을 / 과 / 으로 |
| 월 | 월 | ㄹ | 은 / 이 / 을 / 과 / **로** |
| 일 | 일 | ㄹ | 은 / 이 / 을 / 과 / **로** |

Notes:

- `일` as a unit (day) is ㄹ-final: `3일로`, `3일을`, `3일은`.
- `월` as a unit (month) is ㄹ-final: `12월로`, `12월을`.
- `kg` is written with the Korean reading 킬로그램 in body text, so `5kg은` is read 오킬로그램은 → 은.

## Worked examples

| Written text | Read as | Last syllable | Correct |
|---|---|---|---|
| `<그림 4.4.5>` | 사점사점오 | 오 (none) | `<그림 4.4.5>는` |
| `<표 3.1>` | 삼점일 | 일 (ㄹ) | `<표 3.1>을` |
| `10%` | 십 퍼센트 | 트 (none) | `10%를` |
| `3m` | 삼 미터 | 터 (none) | `3m를` |
| `5kg` | 오 킬로그램 | 램 (ㅁ) | `5kg을` |
| `1일` | 일 | 일 (ㄹ) | `1일로` |
| `2026년` | 이천이십육 년 | 년 (ㄴ) | `2026년은` |
| `12월` | 십이 월 | 월 (ㄹ) | `12월로` |
| `6명` | 육 명 | 명 (ㅇ) | `6명은` |
| `4개` | 사 개 | 개 (none) | `4개는` |
| `105원` | 백오 원 | 원 (ㄴ) | `105원은` |

Before publishing body text, read the number aloud in Korean and apply the table: if the reading ends in a 받침 use `은/이/을/과/으로` (ㄹ: `로`), otherwise use `는/가/를/와/로`.
