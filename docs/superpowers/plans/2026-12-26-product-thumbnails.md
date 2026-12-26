# 상품 목록 썸네일 구현 계획

> **For agentic workers:** Use superpowers:executing-plans to implement this plan task-by-task.

**목표** — 세 상품 목록에서 한국, 베트남 순으로 대표 이미지를 표시한다.

**설계** — [상품 목록 썸네일 설계](../specs/2026-12-26-product-thumbnails-design.md)

**기술 스택** — Python, SQLite, D1, Cloudflare Pages Functions, CSS

## 수집·동기화

- [x] Chrome으로 나라별 검색 응답을 소량 조회해 첫 이미지 필드와 URL 형식을 확인한다.
- [x] 첫 이미지와 누락된 이미지, 기존 SQLite 저장 및 기존 D1 스키마 동기화 사례의 테스트를 추가하고 실패를 확인한다.
- [x] `src/duoc_hoi/decathlon/scrape.py`에서 `to_product`가 첫 이미지 URL을 추출하고 `store`가 `product_image(country, model_id, image_url)`를 상품과 같은 트랜잭션에 갱신한다.
- [x] `src/duoc_hoi/decathlon/sync.py`에서 이미지 테이블을 함께 전송하고 기존 로컬 DB는 빈 이미지 목록으로 처리한다.
- [x] `mise run test`로 테스트를 실행한다.

## 목록 표시

- [x] Node에서 Pages handler를 실행해 양국 이미지가 있는 경우, 한국 전용, 베트남 전용, 양쪽 누락, 기존 D1 스키마를 확인한다.
- [x] `web/functions/index.js`에서 현재 페이지의 이미지 URL을 조회하고 한국 URL부터 선택한다. `web/public/style.css`에서 상품명 왼쪽에 원본 비율을 유지하는 썸네일을 배치한다.
- [x] 세 탭의 가격 표시와 캐시 갱신을 확인하고 `git diff --check`를 실행한다.
