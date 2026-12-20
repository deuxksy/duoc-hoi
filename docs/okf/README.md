# duoc-hoi OKF 문서

## Tutorials

- [시작하기](./tutorials/getting-started.md) — 설치부터 첫 수집, 결과 조회까지 따라 합니다

## How-to

- [결과 조회하고 내보내기](./how-to/query-results.md) — 사기 좋은 제품을 고르고, 세고, CSV로 내보냅니다

## Reference

- [DB 스키마](./reference/schema.md) — `product`, `fx_rate`, `catalog` table과 비교 view 3개

## Explanation

- [시스템 아키텍처](./explanation/architecture.md) — 로컬 수집 → D1 → 환율 Cron Worker → Pages + Cache API 전체 구조와 조회 흐름
- [가격 비교 설계](./explanation/price-comparison-design.md) — 조회를 브랜드별로 나눈 이유, 현지 통화 저장, 알려진 문제
