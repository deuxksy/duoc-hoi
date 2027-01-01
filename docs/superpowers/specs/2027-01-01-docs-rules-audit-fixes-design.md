# 문서·rule 감사 반영

`docs:docs-md-management`와 `rules:agents-md-management` 감사에서 나온 지적을 사용자 승인("전부")으로 반영한다.

- 문서: `README.md` 요약에 약국 비교와 다국어 웹을 적는다. `docs/okf/reference/schema.md`와 hub 설명에 약국 table 2개와 view 1개를 DDL 그대로 더한다. `docs/okf/explanation/architecture.md`에 목차와 `type: Explanation` frontmatter를 넣고 첫 diagram의 따옴표 label을 대시 표기로 바꾼다.
- rule: `.ai/RULES.md`에 `push-catalog`의 `--dry-run`, 전역 tool 안내, OKF v0.3 frontmatter rule을 적는다.

바뀐 `docs/okf` 문서에는 `.ai/RULES.md`의 OKF rule을 같이 적용한다. 뜻이 바뀐 `schema.md`에는 `generated`를 적는다. code에 있는데 문서에 없는 내용이 남은 문서는 `status: draft`로 둔다.

**제외**: `architecture.md`의 약국·다국어 내용 추가, Mermaid 구조 diagram에 약국 추가, arc42·C4·ADR 정비, 나머지 문서 3개의 frontmatter.
