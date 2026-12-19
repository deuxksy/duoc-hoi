# duoc-hoi - 인터넷 정보 수집 DB

**duoc-hoi**는 인터넷에서 조회할 수 있는 정보를 직접 모아 DB로 쌓는 프로젝트입니다. 이름은 베트남어 'được hời'(이득 보고 사다)에서 따왔고, 첫 주제는 베트남 여행 쇼핑입니다. 데카트론 한국 사이트와 베트남 사이트의 전체 상품을 실제 Chrome으로 수집해 SQLite에 저장하고, 같은 제품의 두 나라 가격을 나란히 놓아 베트남에서 사면 얼마나 이득인지 가려냅니다. 가격은 각 나라 통화 그대로 저장하고 환율은 실행할 때마다 그 시점 값을 씁니다.

- [빠른 시작](#빠른-시작)
- [문서 인덱스](#문서-인덱스)
- [라이선스](#라이선스)

## 빠른 시작

필요한 것은 mise와 Google Chrome입니다. Python 3.14와 uv는 `mise install`로 설치됩니다.

도구와 의존성을 설치합니다.

```bash
mise install
uv sync
```

테스트로 환경을 확인합니다. 네트워크와 브라우저 없이 1초 안에 끝납니다.

```bash
uv run pytest
```

전체 상품을 수집합니다. 데카트론 두 사이트에 실제 요청을 보내며 약 10분 걸립니다.

```bash
mkdir -p data
uv run python -m duoc_hoi.decathlon.scrape
```

사기 좋은 제품을 확인합니다.

```bash
sqlite3 -header -column data/decathlon.sqlite "SELECT model_id, brand, kr_price, vn_price_krw, grade FROM worth_buying ORDER BY grade DESC, krw_saved DESC LIMIT 10;"
```

## 문서 인덱스

[프로젝트 문서](docs/README.md) · [OKF 문서 인덱스](docs/okf/README.md)

## 라이선스

[MIT](LICENSE)
