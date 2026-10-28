# BuildLog 데이터베이스

- 보존 중인 기존 개발 데이터베이스: `buildlog.sqlite3`
- 자동 테스트 데이터베이스: 테스트마다 분리된 SQLite3 임시 DB
- 실제 서버 데이터베이스: Supabase PostgreSQL Session pooler
- 데이터 접근: SQLAlchemy
- 데이터 구조 변경: Alembic

연결 정보는 로컬 `backend/.env`에만 설정합니다. 설정이 없거나 잘못되면 실제
서버는 SQLite로 자동 연결하지 않습니다. 기존 SQLite 파일과 데이터는 보존하며,
이번 전환에서 Supabase로 이전하지 않습니다. 실제 비밀값은 이 폴더나 Git 기록에
저장하지 않습니다.

학습 자료 AI 분석 열은 Alembic `0003`에서 추가합니다. 배포 전 backend 폴더에서
`python -m alembic upgrade head`를 실행하고 `python -m alembic current` 결과가
`0003 (head)`인지 확인합니다. 기존 자료는 `not_requested`로 보존됩니다.
