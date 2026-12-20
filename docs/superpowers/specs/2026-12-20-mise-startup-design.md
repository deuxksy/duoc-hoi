# mise 프로젝트 실행 설계

clone한 저장소에서 `mise trust` 뒤 `mise run start`로 상품 수집을 시작한다. 실행 머신에 mise와 Google Chrome이 필요하다.

`mise.toml`과 `mise.lock`은 Python과 uv를 관리한다. `pyproject.toml`은 패키지 설명, 버전, 의존성을 선언하고 `uv.lock`은 의존성을 고정한다.

`start`가 저장 디렉터리를 생성한 뒤 잠긴 의존성으로 수집기를 실행한다. `setup`, `test`, `info`, `version`은 각각 의존성 설치, 단위 테스트, 메타데이터 표시, 버전 조회와 변경을 제공한다.

`check-db`는 수집한 로컬 DB의 무결성을 검사한다. 400번대 인프라 그룹은 400–449를 백업·복구, 450–469를 리소스·호스트 설정, 470–499를 배포·배포 후 검증에 사용한다. 현재 `400-backup`은 SQLite 백업 API로 스냅샷을 `data/backups/`에 저장한다.
