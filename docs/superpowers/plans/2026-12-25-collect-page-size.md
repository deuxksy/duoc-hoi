# 수집 조회 단위 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox syntax for tracking.

**Goal:** 검색 응답이 끊겨 전체 수집이 중단되는 일을 막기 위해 조회 단위를 1,000건에서 250건으로 줄인다.

**Architecture:** `collect`의 분할 기준과 `hitsPerPage`가 함께 쓰는 값만 250으로 바꾼다. 브랜드를 가격 범위로 나누는 구조와 guard는 그대로다.

**Tech Stack:** Python 3.14, pytest(`unittest`), SQLite

**Spec:** `docs/superpowers/specs/2026-12-25-collect-page-size-design.md`

## Global Constraints

- 조회 단위는 250건이다.
- page 단위 조회는 넣지 않는다.
- 재시도(3·10·30초, 최대 세 번)와 60초 timeout은 바꾸지 않는다.

## Review Focus

- 250건을 넘는 브랜드가 가격 범위로 나뉘고 범위마다 250건 이하인가.
- 같은 가격에 251건 이상 몰리면 조용히 넘기지 않고 `조회 결과가 잘림`으로 중단하는가.
- 수집 건수가 브랜드 집계 합계와 여전히 같은가.

## Task 1. 조회 단위 250건

- [x] `tests/test_decathlon_scrape.py`의 `CollectTest`에 `test_default_unit_keeps_every_query_at_most_250_hits`를 추가한다. 251건 브랜드로 `limit` 없이 `collect`를 부르고, 상품 조회가 둘 이상으로 나뉘고 각 `hitsPerPage`가 250 이하이며 251건을 모두 돌려주는지 확인한다. → verify: `1 not greater than 1`로 실패
- [x] `CollectTest`에 `test_raises_when_one_price_holds_more_than_the_query_unit`을 추가한다. 같은 가격 251건이 `조회 결과가 잘림`으로 중단하는지 확인한다. → verify: `RuntimeError not raised`로 실패
- [x] `src/duoc_hoi/decathlon/scrape.py`에서 `LIMIT = 1000`을 `PAGE_SIZE = 250`으로 바꾸고 `collect`의 기본 `limit`에 쓴다. → verify: `mise run test -- -k CollectTest` 10개 통과
- [x] `mise run test`로 회귀를 확인한다. → verify: 46개 전부 통과

## Task 2. 문서 반영

- [x] `.ai/RULES.md`의 수집 section과 Gotchas, `docs/okf/explanation/price-comparison-design.md`, `docs/superpowers/specs/2026-12-20-decathlon-kr-vn-price-compare-design.md`의 1,000건 설명을 250건으로 고친다. → verify: `git grep -n "1,000건"`에 남은 곳이 API 상한 설명과 과거 기록뿐이다

## Task 3. 수집과 D1 반영

- [x] `mise run start`로 전체 수집을 실행한다. → verify: 종료 코드 0, `mise run check-db` 통과
- [x] `mise run push-catalog`로 D1에 올린다. → verify: D1 `product`·`catalog` 건수가 로컬과 같다

## 실행 결과

2026-12-25 기준이다.

- 수집: 403초(한국 252초, 베트남 151초), 재시도 0회. 같은 날 01:50에 1,000건씩 받아 돌린 실행은 한국 첫 가격 범위 조회에서 중단됐다.
- 건수: 한국 5,352건, 베트남 7,303건, 양쪽에 모두 있는 제품 4,138개, 사기 좋은 제품 2,902개, 한국에 없는 제품 2,708개. 2026-12-20보다 한국이 15건 많고 베트남이 11건 적다.
- D1: `product` 12,655행, `catalog` 8,517행으로 로컬과 같고 `fx_rate` 6행은 그대로다.
