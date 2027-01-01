# 비판텐 센시데일리 한국 온라인 몰 가격 구현 계획

- [x] 쿠팡·medic10·리얌 상품 페이지를 Chrome으로 열어 가격 노출 방식을 확인한다.
- [x] `parse_medic10_product`·`collect_medic10`·한국 URL 오버라이드 페어링 테스트를 추가하고 실패를 확인한다.
- [x] 발키리 JSON-LD 파서를 `source` 인자를 받는 공용 함수로 바꾸고 메딕10을 붙인다.
- [x] `pairs.py`의 `bepanthen-sensidaily`를 메딕10 URL로 바꾸고 note에 앱 voucher가를 적는다.
- [x] 저장해 둔 실제 HTML과 실수집 1건으로 파서·페어링을 확인하고 `mise run test`를 통과시킨다.
- [ ] `mise run pharmacy` 뒤 `mise run push-pharmacy`로 D1과 웹에 반영한다(사용자가 요청할 때만 실행).
