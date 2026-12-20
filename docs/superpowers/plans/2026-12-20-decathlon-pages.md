# Decathlon Pages Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox syntax for tracking.

**Goal:** 로컬에서 수집한 데카트론 상품을 Cloudflare Pages에서 조회한다.

**Architecture:** Pages Functions가 D1의 기존 view를 조회하고 HTML을 렌더링한다. 데이터 갱신은 기존 SQLite → D1 절차를 사용한다.

**Tech Stack:** Cloudflare Pages Functions, D1, JavaScript, CSS

**Spec:** `docs/superpowers/specs/2026-12-20-decathlon-pages-design.md`

## Global Constraints

- 수집과 데이터 갱신은 기존 로컬 절차를 사용한다.
- 세 SQL view의 비교 기준을 재사용한다.

## Review Focus

- 특수문자를 포함한 검색은 리터럴로 처리한다.
- 한 나라에만 있는 상품은 해당 나라 가격만 표시한다.
- 외부 상품 링크는 HTTP(S) 주소만 렌더링한다.
- 빈 결과와 DB 오류를 구분한다.
- 페이지 이동 시 검색어와 탭을 보존한다.

## Task 1. Pages 조회 및 화면

- [x] `web/functions/index.js`의 `onRequestGet({ request, env })`에서 `env.DB`를 조회한다. `tab`, `q`, `page`를 받아 세 view에서 25행씩 읽는다.
- [x] `web/public/style.css`에서 모바일 행 배치와 데스크톱 비교 표를 제공한다.
- [x] 로컬 fixture 또는 기존 D1 데이터로 탭, 리터럴 검색, 편측 가격, 링크, 빈 결과, 오류, 페이지 이동을 검증한다.

## Task 2. 배포 검증

- [x] `web/wrangler.toml`에 Pages 빌드 디렉터리와 기존 `shopping-db` binding을 선언한다.
- [x] Pages에 배포한 뒤 실제 URL에서 전체 비교, 구매 추천, 한국 미판매, 검색을 확인한다.
- [x] `mise run test`로 수집기 회귀 검사를 실행한다.

## 배포 및 검증 결과

- `web/`에서 `wrangler pages deploy public --project-name duoc-hoi --branch main`으로 배포했다.
- 운영 Chrome에서 전체 비교, 구매 추천, 한국 미판매, 페이지 이동, 검색 결과 없음, 모바일 가로 넘침 여부를 확인했다.
- 운영 조회 중 기존 FULL OUTER JOIN이 약 3,900만 행을 읽어 503이 발생했다. 양국 모델 ID의 합집합에서 기존 기본 키를 사용하는 LEFT JOIN으로 바꾸고 로컬과 D1에 적용했다.
- 동일 스냅샷에서 세 view의 전체 출력이 일치했고, D1의 빈 검색에서 읽은 행 수가 39,054,785에서 21,198로 줄었다.
- Python 테스트 32개 및 SQLite 무결성 검사를 통과했다.
