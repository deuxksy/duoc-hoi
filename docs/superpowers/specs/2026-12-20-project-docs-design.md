# 사람용 문서 체계 설계

- [목표와 선택](#목표와-선택)
- [문서 구성](#문서-구성)
- [작성 규칙](#작성-규칙)
- [하지 않는 것](#하지-않는-것)
- [완료 기준](#완료-기준)

## 목표와 선택

이 저장소에는 사람이 읽는 문서가 없었다. `docs:docs-md-management` audit는 100점 만점에 10점(F)이었고 README, 문서 hub, LICENSE가 모두 없었다. 저장소 안에서 설치부터 결과 조회까지 따라 할 수 있게 하는 것이 목표다.

문서를 어디에 쓸지는 두 가지를 검토했다.

- Notion에 쓰고 README에는 링크만 둔다. 사용자의 기본 문서 관례다.
- 저장소 안에 직접 쓴다. 공개 저장소라 코드와 함께 읽히고 링크가 밖으로 나가지 않는다.

2026-12-20 사용자가 이 프로젝트는 Notion을 쓰지 않기로 해서 두 번째를 택했다. 구조는 sylph, lllm, statusline, Vesper-X와 같은 README, `docs/README.md`, `docs/okf/README.md`, LICENSE를 따른다.

## 문서 구성

| 문서 | 분면 | 역할 |
| :--- | :--- | :--- |
| `README.md` | - | 요약, 빠른 시작, 문서 인덱스, 라이선스 |
| `docs/README.md` | Reference | `docs/` 아래 directory의 역할 |
| `docs/okf/README.md` | Reference | 4분면 문서 색인 |
| `docs/okf/tutorials/getting-started.md` | Tutorials | 설치부터 첫 수집, 결과 조회까지 따라 하기 |
| `docs/okf/how-to/query-results.md` | How-to | 결과를 고르고 세고 내보내는 SQL |
| `docs/okf/reference/schema.md` | Reference | table 2개와 view 3개의 column과 계산 규칙 |
| `docs/okf/explanation/price-comparison-design.md` | Explanation | 수집, 저장, 판정 방식을 그렇게 정한 이유 |
| `LICENSE` | - | MIT. sylph와 같은 저작권 표기 |

## 작성 규칙

- 사람용 문서와 AI agent 문서(`.ai/RULES.md`, `docs/superpowers/`)는 분리한다. `docs/superpowers/`는 사람용 색인에 올리지 않는다.
- 분면마다 한 문서가 한 역할만 맡는다. 명령의 최소 집합은 README, 단계별 설명은 Tutorials, SQL은 How-to, column은 Reference, 이유는 Explanation에 둔다.
- 문서에 넣는 명령과 SQL은 실제로 실행해 본다. 전체 수집은 외부 사이트 요청이라 실행하지 않고, code의 출력 형식과 저장된 값으로 확인한다.
- 상품 수와 환율은 실행마다 달라지므로 예시 출력에만 넣고 기준일을 적는다.

## 하지 않는 것

- Notion 연동. 사용자가 이 프로젝트에서는 쓰지 않기로 했다.
- Architecture 문서(arc42, C4)와 ADR. audit 대상 산출물이 없었고, 설명은 Explanation 문서 하나로 충분하다.
- `docs/archive/` 생성. 보관할 외부 문서가 없다.

## 완료 기준

- README 요약이 100~500자다.
- README와 hub의 상대 link와 목차 link가 모두 열린다.
- 고립 문서가 없다. `docs/`의 사람용 markdown은 모두 hub에 색인된다.
- 문서의 명령과 SQL이 실제 환경에서 동작한다.
