# BuildLog 백엔드

FastAPI로 만든 BuildLog API 프로젝트입니다.

## 가상환경과 패키지

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## 실행

먼저 `.env.example`을 참고해 이 폴더(`backend`)에 `.env`를 만들고,
Supabase Dashboard의 **Session pooler URI**를 `DATABASE_URL`에 입력합니다.
`postgresql://` URI는 애플리케이션에서 `psycopg` 드라이버용으로 변환합니다.
비밀번호에 특수 문자가 있으면 URL 인코딩된 값을 사용하고 Supabase가 제공한 SSL
옵션을 유지합니다. 실제 연결 문자열은 코드나 Git에 저장하지 않습니다.

```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

- API 기본 주소: `http://localhost:8000`
- 상태 확인: `http://localhost:8000/api/health`
- API 문서: `http://localhost:8000/docs`

## Supabase 연결 확인

1. 백엔드와 프런트엔드 서버를 실행합니다.
2. 브라우저에서 `http://localhost:5173/signup`을 열어 새 계정을 만듭니다.
3. `http://localhost:5173/login`에서 방금 만든 계정으로 로그인합니다.
4. 로그인 후 홈 화면이 열리고 새로고침 뒤에도 로그인 상태가 유지되는지 확인합니다.

회원가입이 성공하면 `users`, 로그인까지 성공하면 `auth_sessions` 테이블을 통한
읽기·쓰기가 확인됩니다. 연결 오류가 발생하면 서버 로그에 연결 문자열 자체를
출력하지 말고 아래 설정 항목을 점검합니다.

## 테스트

```powershell
.\.venv\Scripts\python.exe -m pytest
```

실제 환경 변수는 `.env.example`을 참고해 `.env`에 저장합니다.

## 학습 자료 AI 분석

`/materials`에서 저장한 이미지와 영상의 자동 요약을 사용하려면 `backend/.env`에
다음 한 줄만 추가합니다. 실제 key는 문서나 Git에 저장하지 않습니다.

```dotenv
OPENAI_API_KEY=사용자_OpenAI_API_key
```

분석 모델, 전사 모델, timeout, worker와 frame 수는 코드 기본값을 사용하므로 별도
설정이 필요하지 않습니다. key가 없거나 OpenAI 호출이 실패해도 자료 원본 등록·목록·
원본 보기·삭제는 정상 동작하고 분석 상태만 실패로 표시됩니다.

영상 분석에 필요한 FFmpeg 실행 파일은 `imageio-ffmpeg` 패키지가 함께 설치합니다.

`DATABASE_URL`이 없거나 PostgreSQL 형식이 아니면 서버와 Alembic은 시작하지 않으며,
SQLite로 자동 연결하지 않습니다. 이 경우 다음 항목을 확인합니다.

- `.env`가 `backend/.env`에 있는지
- Supabase의 Direct connection이나 Transaction pooler가 아닌 Session pooler URI인지
- 사용자 이름, 호스트, 포트와 데이터베이스 이름을 빠뜨리지 않았는지
- 비밀번호의 특수 문자를 URL 인코딩했는지
- Supabase가 안내한 SSL 옵션을 연결 문자열에 유지했는지

Alembic은 `alembic_version` 테이블로 적용된 변경을 추적하므로 같은 명령을 다시
실행해도 이미 적용된 변경을 다시 만들지 않습니다. 기존
`../database/buildlog.sqlite3` 파일은 삭제하지 않으며 데이터 이전에는 사용하지
않습니다. 자동 테스트만 테스트마다 분리된 임시 SQLite 데이터베이스를 사용합니다.
