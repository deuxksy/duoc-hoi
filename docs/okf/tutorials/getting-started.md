# 시작하기

- [배울 것](#배울-것)
- [준비물](#준비물)
- [1단계: 도구 설치](#1단계-도구-설치)
- [2단계: 환경 확인](#2단계-환경-확인)
- [3단계: 첫 수집](#3단계-첫-수집)
- [4단계: 결과 보기](#4단계-결과-보기)
- [다음에 읽을 것](#다음에-읽을-것)

## 배울 것

이 문서를 끝내면 duoc-hoi를 설치하고, 데카트론 한국 사이트와 베트남 사이트의 전체 상품 가격을 DB 하나에 모으고, 베트남에서 사면 이득인 제품을 직접 고를 수 있습니다.

## 준비물

- mise: Python 3.14와 uv를 설치합니다.
- Google Chrome: 수집이 실제 Chrome 안에서 돌아갑니다.
- 인터넷 연결: 데카트론 두 사이트와 환율 API에 접근합니다.

저장소를 내려받고 그 안으로 들어갑니다.

```bash
git clone https://github.com/deuxksy/duoc-hoi.git
cd duoc-hoi
```

## 1단계: 도구 설치

`mise install`은 `mise.toml`에 적힌 Python 3.14와 uv를 설치합니다. `uv sync`는 프로젝트가 쓰는 package를 `.venv`에 설치합니다.

```bash
mise install
uv sync
```

Python이 제대로 설치됐는지 버전을 확인합니다. 3.14가 보이면 됩니다.

```bash
uv run python --version
```

```text
Python 3.14.11
```

## 2단계: 환경 확인

테스트를 돌려 설치가 끝났는지 확인합니다. 테스트는 네트워크와 브라우저 없이 1초 안에 끝납니다.

```bash
uv run pytest
```

마지막 줄에 `passed`가 보이면 준비가 끝난 것입니다.

## 3단계: 첫 수집

DB 파일은 `data/` 아래에 생깁니다. 이 directory는 git에 들어 있지 않아서 직접 만들어야 합니다. 만들지 않으면 수집을 끝까지 기다린 뒤 마지막 저장 단계에서 실패합니다.

```bash
mkdir -p data
```

수집을 시작합니다.

```bash
uv run python -m duoc_hoi.decathlon.scrape
```

이 명령은 네 가지를 차례로 합니다.

1. 그 시점의 환율을 가져옵니다. 가져오지 못하면 수집을 시작하지 않습니다.
2. Chrome을 하나 띄워 데카트론 한국 사이트의 홈페이지를 엽니다.
3. 한국 상품 전체를 모은 뒤 같은 방식으로 베트남 상품 전체를 모읍니다.
4. 두 나라 상품을 `data/decathlon.sqlite`에 한 번에 저장합니다.

나라별로 수집이 끝날 때마다 `KR 수집 완료: 누적 5337건, 112초` 형식의 줄이 한 번씩 출력됩니다. 한국은 2분 안팎이고 베트남은 상품이 많아 몇 분 더 걸립니다. 베트남 쪽 큰 응답이 중간에 끊겨 다시 보내지면 10분 가까이 걸리기도 하므로, 그 사이에 출력이 없어도 기다리면 됩니다.

수집 중에 `검색 API 재시도`라는 글이 보일 수 있습니다. 끊긴 응답을 다시 보내는 정상 동작입니다.

끝나면 다음과 같은 세 줄이 출력됩니다. 숫자는 2026-12-20 실행 결과이며 그때그때 다릅니다.

```text
KR 5337개, VN 7314개, 양쪽에 모두 있는 제품 4146개
사기 좋은 제품(한국보다 10% 이상 싼 것) 2892개, 1 USD = 1343.96 KRW = 26026.4 VND
DB: <저장소 경로>/data/decathlon.sqlite
```

## 4단계: 결과 보기

`worth_buying` view에는 베트남에서 사면 한국보다 10% 이상 싼 제품이 듭니다. 등급이 높고 아끼는 돈이 많은 다섯 개를 봅니다.

```bash
sqlite3 -header -column data/decathlon.sqlite "SELECT kr_price, ROUND(vn_price_krw) AS vn_price_krw, cheaper_pct, grade, kr_name FROM worth_buying ORDER BY grade DESC, krw_saved DESC LIMIT 5;"
```

```text
kr_price  vn_price_krw  cheaper_pct  grade                  kr_name
--------  ------------  -----------  -----  ----------------------------------------
285000.0      129044.0         54.7      5  여성 하이킹 방한 파카 NH900
299000.0      144536.0         51.7      5  아동 골프 클럽 4종 세트 오른손잡이용 100
199000.0       89283.0         55.1      5  남성 백패킹 백팩 50+10L MT500 에어
149000.0       51587.0         65.4      5  남성 러닝화 킵라이드 맥스
149000.0       61914.0         58.4      5  벽걸이 농구 골대 K900
```

- `kr_price`는 한국 판매가입니다.
- `vn_price_krw`는 베트남 판매가를 이번 실행의 환율로 원화로 바꾼 값입니다.
- `cheaper_pct`는 베트남에서 살 때 싸지는 비율입니다.
- `grade`는 10%마다 1씩 오르는 등급이며 5가 가장 쌉니다.

## 다음에 읽을 것

- [결과 조회하고 내보내기](../how-to/query-results.md): 브랜드로 고르기, 등급별로 세기, CSV로 내보내기
- [DB 스키마](../reference/schema.md): table과 view의 column 설명
- [가격 비교 설계](../explanation/price-comparison-design.md): 이렇게 수집하고 판정하는 이유
