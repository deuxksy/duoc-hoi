# duoc-hoi - 인터넷 정보 수집 DB

**duoc-hoi**는 인터넷에서 조회할 수 있는 정보를 직접 모아 DB로 쌓고 웹으로 비교하는 프로젝트입니다. 이름은 베트남어 'được hời'(이득 보고 사다)에서 따왔고, 첫 주제는 베트남 여행 쇼핑입니다. 데카트론 한국·베트남 전체 상품을 실제 Chrome으로 수집해 SQLite와 Cloudflare D1에 저장하고, 매일 갱신되는 환율로 베트남에서 사면 얼마나 이득인지 Cloudflare Pages 웹에서 바로 확인합니다.

- [빠른 시작](#빠른-시작)
- [문서 인덱스](#문서-인덱스)
- [라이선스](#라이선스)

## 빠른 시작

저장소를 clone하고 프로젝트 루트로 이동합니다. 실행 환경에는 mise와 Google Chrome이 필요합니다.

```bash
mise trust
mise run start
```

첫 실행에서 Python, uv, Python 패키지를 준비합니다. 전체 수집은 데카트론 두 사이트에 실제 요청을 보내며 약 10분 걸립니다.

작업 목록은 `mise tasks`에서 확인합니다. 처음이라면 `100-info`로 프로젝트를 확인하고 `200-start`로 수집을 시작합니다. 수집한 DB는 `290-check-db`로 확인하고 `400-backup`으로 보관합니다. 코드를 변경했으면 배포 전에 `300-test`를 실행합니다.

| 명령 | 용도 |
| :--- | :--- |
| `mise run setup` | 수집 실행 전에 Python 패키지만 설치 |
| `mise run backup` | 현재 SQLite DB의 스냅샷을 `data/backups/`에 저장 |
| `mise run pull-fx` | D1 `fx_rate` 일별 환율 이력을 로컬 SQLite로 병합 |
| `mise run push-catalog` | 로컬 `product`·`catalog`·view를 D1에 반영 (`fx_rate` 보존) |
| `mise run deploy-web` | `web/` Cloudflare Pages 프로덕션 배포 |
| `mise run deploy-fx` | `worker/` 매일 KST 06:00 환율 Cron Worker 배포 |
| `mise run test` | 브라우저와 네트워크 없이 단위 테스트 실행 |
| `mise run check-db` | 수집한 SQLite DB의 무결성 검사 |
| `mise run info` | 프로젝트 이름, 버전, 설명 표시 |
| `mise run version` | 현재 패키지 버전 확인 |
| `mise run version -- --bump patch` | 패치 버전 올리기 |

사기 좋은 제품의 가격과 한국·베트남 상품 페이지를 확인합니다.

```bash
sqlite3 -readonly -header -column data/decathlon.sqlite "
SELECT model_id, brand, kr_price, vn_price_krw, grade, kr_url, vn_url
FROM worth_buying
ORDER BY grade DESC, krw_saved DESC
LIMIT 10;"
```

## 문서 인덱스

### Tutorials
- [시작하기](./docs/okf/tutorials/getting-started.md) - 설치부터 첫 수집, 결과 조회까지 따라 하기

### How-To Guides
- [결과 조회하고 내보내기](./docs/okf/how-to/query-results.md) - 사기 좋은 제품 선별, 브랜드 검색, CSV 내보내기

### Reference
- [프로젝트 문서 허브](./docs/README.md) - `docs/` 하위 디렉터리 안내
- [OKF 문서 인덱스](./docs/okf/README.md) - Diátaxis 4분면 전체 문서 색인
- [DB 스키마](./docs/okf/reference/schema.md) - `product`, `fx_rate`, `catalog` 테이블과 비교 view 3개 사양

### Explanation
- [시스템 아키텍처](./docs/okf/explanation/architecture.md) - 로컬 수집 → D1 → 환율 Cron Worker → Pages + Cache API 구조
- [가격 비교 설계](./docs/okf/explanation/price-comparison-design.md) - 브랜드별 분할 수집, 현지 통화 저장, 판정 기준과 한계

## 라이선스

[MIT](LICENSE)
