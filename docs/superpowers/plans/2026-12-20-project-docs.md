# 사람용 문서 체계 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**상태:** Task 1~7은 2026-12-20에 audit와 사용자 승인을 거쳐 인라인(Native)으로 실행을 마쳤다.

**Goal:** README, 문서 hub, Diátaxis 4분면 문서, LICENSE를 만들어 저장소 안에서 설치부터 결과 조회까지 따라 할 수 있게 한다.

**Architecture:** `README.md`가 요약과 빠른 시작을 맡고 `docs/README.md`와 `docs/okf/README.md`가 색인한다. 내용은 분면별로 `docs/okf/` 아래 네 문서에 나눈다.

**Tech Stack:** Markdown(GFM), Mermaid, sqlite3 CLI

**Spec:** `docs/superpowers/specs/2026-12-20-project-docs-design.md`

## 목차

- [Global Constraints](#global-constraints)
- [Review Focus](#review-focus)
- [Task 1: README와 hub](#task-1-readme와-hub)
- [Task 2: Tutorials 문서](#task-2-tutorials-문서)
- [Task 3: How-to 문서](#task-3-how-to-문서)
- [Task 4: Reference 문서](#task-4-reference-문서)
- [Task 5: Explanation 문서](#task-5-explanation-문서)
- [Task 6: LICENSE](#task-6-license)
- [Task 7: 검증](#task-7-검증)

## Global Constraints

- README는 audit 때 승인받은 diff 그대로 쓴다. Notion link는 넣지 않는다.
- `docs/superpowers/`는 사람용 색인에 올리지 않는다.
- 문서에 넣는 명령과 SQL은 실행해 확인한다. 전체 수집은 실행하지 않는다.
- Table은 좌측 정렬(` :--- `)이고 Mermaid는 `graph`만 쓴다.

## Review Focus

문서에 적은 명령을 모두 실행해 보고 찾은 것이다.

- sqlite3 3.54.0에서 `-csv`는 header를 끈다. `-header -csv` 순서면 첫 줄에 column 이름이 나오지 않는다. How-to의 CSV export는 `-csv -header` 순서로 적었다.
- 전체 수집 시간은 실행마다 차이가 크다. 2026-12-20 실측은 한국 94~132초, 베트남은 98초와 464초였다. 베트남 응답이 끊겨 다시 보내지면 늘어난다.
- 전체 수집은 이번 작업에서 실행하지 않았다. 출력은 지난 실행 log(`final-run.log`)와 저장된 값으로 확인했다.
- Mermaid diagram 3개는 rendering을 확인하지 않았다. 이 machine에 `mmdc`가 없다.

## Task 1: README와 hub

- [x] **Step 1: `README.md`, `docs/README.md`, `docs/okf/README.md` 작성** - Run: 요약 글자 수 확인. Expected: 260자
- [x] **Step 2: 검증** - Run: 상대 link 확인. Expected: 깨진 link 0개

## Task 2: Tutorials 문서

- [x] **Step 1: `docs/okf/tutorials/getting-started.md` 작성** - 설치, 환경 확인, 첫 수집, 결과 보기
- [x] **Step 2: 검증** - Run: 문서의 query 실행. Expected: 5행

## Task 3: How-to 문서

- [x] **Step 1: `docs/okf/how-to/query-results.md` 작성** - SQL recipe 8개
- [x] **Step 2: 검증** - Run: SQL block과 CSV export 실행. Expected: 오류 0건

## Task 4: Reference 문서

- [x] **Step 1: `docs/okf/reference/schema.md` 작성** - `SCHEMA`의 table 2개, view 3개
- [x] **Step 2: 검증** - Run: `pragma_table_info`로 column 대조. Expected: 불일치 0개

## Task 5: Explanation 문서

- [x] **Step 1: `docs/okf/explanation/price-comparison-design.md` 작성** - 요청 방식, 조회 분할, 환율, 판정, 오류 처리의 이유
- [x] **Step 2: 검증** - 문서의 수치가 `data/decathlon.sqlite`와 spec과 같은지 확인

## Task 6: LICENSE

- [x] **Step 1: sylph의 `LICENSE`를 복사** - Run: `diff`. Expected: 차이 없음

## Task 7: 검증

- [x] **Step 1: link와 목차 anchor 확인** - Expected: 깨진 것 0개
- [x] **Step 2: 고립 문서 확인** - Expected: `docs/` 사람용 markdown이 모두 hub에 색인됨
- [x] **Step 3: 점수 재평가** - Expected: 100점(A)
