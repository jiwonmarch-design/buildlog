# 비공개 학습 자료함 상세 설계서(SDD)

## 1. 문서 정보

| 항목 | 내용 |
| --- | --- |
| 기능 | 비공개 학습 자료함 |
| 상태 | Phase 15-1~15-5 구현 및 자동 검증 완료 |
| 작성일 | 2026-10-27 |
| 기준 문서 | `docs/PRD.md` 12장, `docs/spec.md` 14장, `docs/plan.md` Phase 15 |
| 기준 구현 | React + TypeScript + React Router, FastAPI, SQLAlchemy, Alembic, Supabase PostgreSQL |
| 테스트 DB | 격리된 SQLite3 |

이 문서는 Phase 15의 구현 구조와 계약을 정의합니다. 2026-10-27에 Phase 15-1부터 15-5까지 구현했으며, 기존 대시보드·로그인·기록 기능의 범위는 변경하지 않았습니다.

## 2. 목표와 범위

### 2.1 목표

- 로그인한 사용자가 제목, 선택 메모와 파일 한 개를 등록합니다.
- PNG·JPG는 최대 5MiB, MP4는 최대 30MiB까지 허용합니다.
- 파일 본문은 `backend/uploads` 아래에, 메타정보는 Supabase PostgreSQL의 `materials` 테이블에 저장합니다.
- 작성자는 자신의 자료만 목록 조회, 원본 보기와 삭제를 할 수 있습니다.
- 기존 HttpOnly 세션 쿠키와 `get_current_user`를 그대로 사용합니다.
- 이미 존재하는 `/materials` 화면을 실제 API에 연결하고, 디자인 확인용 예시 데이터는 제거합니다.

### 2.2 포함 범위

- 파일 선택과 브라우저 측 사전 검증
- `materials` 테이블과 Alembic 마이그레이션
- 등록, 목록·필터, 원본 보기, 삭제 API
- `/materials` 화면의 실제 데이터 연결
- 권한, 입력, 저장 실패와 파일 정합성 테스트

### 2.3 제외 범위

- 자료 수정, 파일 교체, 복수 파일 업로드
- 공개 링크, 공유, 댓글, 좋아요
- AI 요약·분석·추천 호출
- 썸네일 생성, 영상 변환·스트리밍 최적화
- 클라우드 오브젝트 스토리지와 CDN
- 사용자별 저장 용량 제한과 페이지네이션

## 3. 현재 구조와 변경 경계

### 3.1 재사용하는 현재 구조

- 프런트엔드는 React Router의 보호 경로 `/materials`와 `AuthProvider`를 사용합니다.
- 공통 `apiRequest`는 `credentials: 'include'`로 세션 쿠키를 전달합니다.
- FastAPI의 `get_current_user`가 세션 쿠키를 검증하고 현재 `User`를 반환합니다.
- SQLAlchemy 세션과 Alembic 흐름은 기존 방식을 유지합니다.
- 실행 DB는 Supabase PostgreSQL, 자동 테스트 DB는 SQLite3입니다.

### 3.2 변경 금지 경계

- 로그인 쿠키 이름, 로그인 만료 규칙과 `get_current_user`의 동작을 바꾸지 않습니다.
- 기존 사용자, 세션, 대시보드와 기록 관련 테이블·API를 변경하지 않습니다.
- 환경변수의 실제 값과 비밀정보를 문서나 코드에 넣지 않습니다.
- `backend/uploads`를 FastAPI `StaticFiles`로 공개하지 않습니다.

### 3.3 예정 구성

```mermaid
flowchart LR
    UI[React /materials] -->|쿠키 포함 API| API[FastAPI materials router]
    API --> AUTH[get_current_user]
    API --> SVC[material_storage service]
    API --> DB[(Supabase PostgreSQL<br/>materials metadata)]
    SVC --> FS[(backend/uploads<br/>private files)]
```

자료 목록에는 저장 상대 경로나 절대 경로를 반환하지 않습니다. 브라우저는 원본 파일도 FastAPI의 소유권 검사 뒤에만 받습니다.

## 4. 핵심 설계 결정

1. **메타정보와 파일 본문을 분리합니다.** 검색·권한·정렬은 DB가 담당하고, 큰 바이너리는 서버 파일 시스템에 둡니다.
2. **모든 자료 쿼리는 사용자 범위를 포함합니다.** ID로 먼저 찾은 뒤 별도로 권한을 비교하지 않고 `id`와 `user_id`를 같은 조건에 넣습니다.
3. **클라이언트 값으로 소유자를 정하지 않습니다.** `user_id`는 요청으로 받지 않고 `current_user.id`만 사용합니다.
4. **원본 이름을 저장 경로로 사용하지 않습니다.** 서버가 UUID 기반 이름을 생성하고 DB에는 업로드 루트 기준 상대 경로만 저장합니다.
5. **크기는 스트리밍 중 계산합니다.** `Content-Length`, 브라우저 MIME과 확장자만 신뢰하지 않습니다.
6. **파일과 DB 사이 실패를 보상 처리합니다.** 등록 중 DB 실패 시 파일을 제거하고, 삭제 중 DB 실패 시 격리한 파일을 복원합니다.
7. **PostgreSQL과 SQLite3에서 공통으로 동작하게 합니다.** 미디어 타입은 PostgreSQL 전용 enum 대신 문자열과 `CheckConstraint`를 사용합니다.
8. **시각은 기존 모델과 같이 UTC naive 값으로 저장합니다.** API 응답 직렬화 때 UTC임을 일관되게 다룹니다.

## 5. 데이터 설계

### 5.1 `materials` 테이블

| 열 | SQLAlchemy 기준 | Null | 규칙 |
| --- | --- | --- | --- |
| `id` | `Integer`, PK | 불가 | 자동 증가 식별자 |
| `user_id` | `Integer`, FK | 불가 | `users.id`, `ON DELETE CASCADE` |
| `title` | `String(100)` | 불가 | 공백 제거 후 1~100자 |
| `memo` | `String(1000)` | 가능 | 빈 문자열은 `NULL`, 그 외 최대 1,000자 |
| `original_filename` | `String(255)` | 불가 | 표시용 파일명, 경로 부분 제거 |
| `stored_path` | `String(500)` | 불가 | 업로드 루트 기준 상대 경로, `UNIQUE` |
| `media_type` | `String(32)` | 불가 | `image/png`, `image/jpeg`, `video/mp4`만 허용 |
| `size_bytes` | `BigInteger` | 불가 | 0보다 큰 실제 바이트 수 |
| `created_at` | `DateTime` | 불가 | UTC, 생성 후 변경 없음 |

제약과 인덱스:

- `ck_materials_media_type`: 세 MIME 값만 허용합니다.
- `ck_materials_size_positive`: `size_bytes > 0`을 보장합니다.
- `ix_materials_user_created`: `(user_id, created_at, id)` 복합 인덱스를 둡니다.
- 목록은 `created_at DESC, id DESC`로 정렬해 같은 시각에도 순서가 안정적이게 합니다.
- `User.materials` 관계에는 `cascade="all, delete-orphan"`를 설정합니다.

DB 길이·체크 제약은 최후 방어선입니다. 사용자에게 읽기 쉬운 오류를 주기 위한 입력 검증은 API 스키마와 서비스에서 먼저 수행합니다.

### 5.2 API 응답 모델

`MaterialResponse`는 아래 필드만 노출합니다.

```json
{
  "id": 17,
  "title": "React 상태 관리 정리",
  "memo": "복습할 부분",
  "original_filename": "state-flow.png",
  "media_type": "image/png",
  "media_kind": "image",
  "size_bytes": 248392,
  "created_at": "2026-10-27T08:30:00Z",
  "file_url": "/api/materials/17/file"
}
```

- `stored_path`와 서버 절대 경로는 응답하지 않습니다.
- `media_kind`는 `media_type`에서 파생한 `image | video`입니다.
- `file_url`은 편의 필드이며, 그 URL 자체가 공개 권한을 주지는 않습니다.

목록 응답은 필터에 적용된 `items`와 현재 사용자의 전체 종류별 개수를 함께 반환합니다.

```json
{
  "items": [],
  "counts": { "all": 0, "image": 0, "video": 0 }
}
```

첫 범위에서는 페이지네이션하지 않습니다. 자료가 많아질 때 cursor 방식 페이지네이션을 별도 요구사항으로 추가합니다.

## 6. 파일 저장 설계

### 6.1 디렉터리 구조

```text
backend/uploads/
├─ .tmp/                         # 등록 중인 임시 파일
├─ .trash/                       # 삭제 처리 중 격리 파일
└─ materials/
   └─ {user_id}/
      └─ {uuid}.{png|jpg|mp4}
```

- 업로드 루트는 `backend` 프로젝트 디렉터리를 기준으로 한 고정 경로에서 계산합니다.
- DB에는 `materials/{user_id}/{uuid}.{ext}` 형태만 저장합니다.
- 디렉터리는 `parents=True, exist_ok=True`로 만들되, 오류를 삼키지 않습니다.
- `.gitignore`에는 `backend/uploads/**`를 추가하고 폴더 유지용 파일만 예외로 둘 수 있습니다.

### 6.2 경로 안전성

- 원본 파일명에는 `Path(name).name`을 적용해 디렉터리 부분을 제거합니다.
- NUL과 제어문자를 제거하고, 빈 이름이면 미디어 타입에 따른 안전한 표시명을 만듭니다.
- 표시용 이름은 255자 이내로 제한하되 확장자는 보존합니다.
- 파일을 열기 전에 `(upload_root / stored_path).resolve()`가 `upload_root.resolve()` 아래인지 확인합니다.
- 심볼릭 링크를 따라 업로드 루트 밖 파일을 읽지 않도록 실제 경로의 포함 관계를 다시 검사합니다.
- 저장 파일명은 사용자 입력을 포함하지 않습니다.

### 6.3 형식과 크기 상수

| 형식 | 허용 확장자 | 저장 MIME | 최대 크기 |
| --- | --- | --- | --- |
| PNG | `.png` | `image/png` | `5 * 1024 * 1024` bytes |
| JPG | `.jpg`, `.jpeg` | `image/jpeg` | `5 * 1024 * 1024` bytes |
| MP4 | `.mp4` | `video/mp4` | `30 * 1024 * 1024` bytes |

MiB는 1,048,576 bytes로 계산합니다. 한계값과 정확히 같은 파일은 허용하고 1 byte 초과부터 `413`으로 거절합니다.

### 6.4 실제 형식 확인

- PNG: 시작 바이트가 PNG 표준 시그니처와 일치해야 합니다.
- JPEG: 시작 마커가 JPEG SOI이고 파일 구조를 판별할 수 있어야 합니다.
- MP4: 초기 box 구조에 유효한 `ftyp` brand가 있어야 합니다.
- 확장자, 선언 MIME과 실제 서명이 허용 형식 하나로 일치해야 합니다.
- 직접 만든 부분 검사 대신 유지 가능한 검증 라이브러리를 우선 검토하되, 도입 시 버전을 고정하고 PNG/JPEG/MP4만 허용합니다.
- 형식 검사를 통과해도 브라우저에는 `X-Content-Type-Options: nosniff`를 보냅니다.

## 7. API 상세 계약

모든 API의 prefix는 `/api/materials`이고 `Depends(get_current_user)`를 사용합니다.

### 7.1 자료 등록

`POST /api/materials`

- 요청: `multipart/form-data`
- part: `title` 문자열, `memo` 선택 문자열, `file` 파일 정확히 한 개
- 성공: `201 Created`, 본문은 `MaterialResponse`
- 서버는 요청의 `user_id` 필드를 받거나 신뢰하지 않습니다.

검증 순서:

1. 인증 확인
2. 제목 trim 및 길이 확인
3. 메모 길이 확인, 빈 문자열이면 `NULL` 정규화
4. 파일 존재와 단일 part 확인
5. 확장자와 선언 MIME의 허용 여부 확인
6. 임시 파일로 청크 저장하며 실제 크기 확인
7. 실제 파일 서명과 확장자·MIME 일치 확인
8. 최종 파일과 메타정보 저장

### 7.2 자료 목록

`GET /api/materials?kind=all|image|video`

- `kind` 기본값: `all`
- 성공: `200 OK`, `MaterialListResponse`
- `image`: `image/png`, `image/jpeg`
- `video`: `video/mp4`
- 지원하지 않는 값: `422 Unprocessable Entity`
- `counts`는 선택 필터와 관계없이 현재 사용자의 전체 자료를 기준으로 계산합니다.
- 모든 목록·개수 쿼리는 `user_id == current_user.id`를 포함합니다.

### 7.3 원본 보기

`GET /api/materials/{material_id}/file`

- 자료 ID와 현재 사용자 ID를 동시에 조건으로 조회합니다.
- 성공: `200 OK` 파일 응답
- `Content-Type`: DB의 검증된 `media_type`
- `Content-Disposition`: `inline`과 안전하게 인코딩한 원본 파일명
- `Cache-Control`: `private, no-store`
- `X-Content-Type-Options`: `nosniff`
- 다른 사용자 자료와 없는 자료는 모두 `404`로 응답합니다.
- 메타정보는 있지만 실제 파일이 없거나 경로가 안전하지 않으면 외부에는 일반 오류를 반환하고 서버에는 material ID 중심의 진단 로그를 남깁니다.
- MP4 range request 최적화는 이번 범위에 포함하지 않습니다. 30MiB 제한 내 일반 파일 응답을 사용합니다.

### 7.4 자료 삭제

`DELETE /api/materials/{material_id}`

- 자료 ID와 현재 사용자 ID를 동시에 조건으로 조회합니다.
- 성공: `204 No Content`
- 다른 사용자 자료와 없는 자료는 모두 `404`입니다.
- 삭제 전 사용자 확인은 프런트엔드 UX일 뿐이며, 서버 소유권 검사를 대신하지 않습니다.

### 7.5 공통 오류

기존 API 형식에 맞춰 사용자 메시지는 `detail.message`에 둡니다.

| 상태 | 상황 |
| --- | --- |
| `401` | 로그인 쿠키 없음·무효·만료 |
| `404` | 자료 없음 또는 다른 사용자 소유 |
| `413` | 종류별 최대 파일 크기 초과 |
| `422` | 제목·메모·파일·필터 검증 실패 |
| `500` | DB, 파일 시스템 또는 예상하지 못한 내부 실패 |

- 내부 경로, SQL, 예외 stack, 다른 사용자 존재 여부는 응답하지 않습니다.
- FastAPI의 기본 배열형 validation error와 `detail.message`형 도메인 오류를 프런트엔드가 모두 처리합니다.

## 8. 등록 트랜잭션과 실패 복구

파일 시스템과 PostgreSQL은 하나의 ACID 트랜잭션으로 묶을 수 없으므로 다음 순서와 보상 처리를 사용합니다.

```mermaid
sequenceDiagram
    participant C as React
    participant A as FastAPI
    participant F as File system
    participant D as PostgreSQL
    C->>A: multipart upload + cookie
    A->>F: .tmp에 청크 저장·크기 계산
    A->>A: 파일 서명 검증
    A->>F: 최종 경로로 atomic rename
    A->>D: metadata INSERT + COMMIT
    alt DB 성공
        A-->>C: 201 MaterialResponse
    else DB 실패
        A->>D: ROLLBACK
        A->>F: 최종·임시 파일 제거
        A-->>C: 오류 응답
    end
```

구체 규칙:

- 파일은 64KiB 정도의 고정 청크로 읽으며 종류별 한계를 넘는 즉시 중단합니다.
- 임시 파일은 `.tmp/{uuid}.part`에 저장합니다.
- 검증 성공 후 같은 파일 시스템 내 최종 경로로 `replace`하여 원자적으로 이동합니다.
- DB commit까지 완료된 뒤에만 `201`을 반환합니다.
- 어떤 예외에서도 열린 핸들을 닫고 임시 파일을 제거하는 `finally` 경로를 둡니다.
- 최종 이동 뒤 DB가 실패하면 최종 파일을 제거하고 rollback합니다.
- 보상 삭제도 실패하면 오류 로그에 익명화된 사용자 ID, 생성 UUID와 단계만 남기고 운영 정리 대상으로 표시합니다.

## 9. 삭제 정합성과 복구

삭제는 다음 순서로 처리합니다.

1. `id + current_user.id`로 자료를 조회합니다.
2. 실제 경로의 업로드 루트 포함 여부를 확인합니다.
3. 파일을 `.trash/{uuid}`로 원자 이동해 더 이상 원본 API에서 노출되지 않게 합니다.
4. DB 행을 삭제하고 commit합니다.
5. commit 성공 후 격리 파일을 제거합니다.
6. DB commit이 실패하면 rollback하고 격리 파일을 원래 위치로 복원합니다.

최종 격리 파일 제거가 실패하면 성공으로 가장하지 않고 `500`을 반환하며 서버 로그와 정리 대상에 남깁니다. 이 경우 DB 행은 이미 사라질 수 있으므로 재시도는 `404`가 될 수 있습니다. 구현 단계에서는 다음 보완을 함께 적용합니다.

- 서버 시작 시 일정 시간보다 오래된 `.tmp`와 `.trash` 파일을 안전한 범위에서 정리합니다.
- 정리 대상은 생성 UUID만 로그에 남기고 사용자 원본 파일명과 파일 내용은 기록하지 않습니다.
- 운영상 강한 원자성이 필요해지면 `deletion_pending` 상태와 비동기 작업을 도입하는 별도 설계를 작성합니다. 이번 단일 서버 범위에는 상태 열을 추가하지 않습니다.

파일이 이미 유실된 상태에서 삭제를 요청한 경우에는 DB 행을 정리할 수 있도록 진단 로그를 남기고 삭제를 계속하는 정책을 사용합니다. 반대로 저장 경로가 루트 밖을 가리키면 외부 파일은 절대 건드리지 않고 `500`으로 중단합니다.

## 10. 백엔드 구성 설계

### 10.1 파일 역할

| 파일 | 책임 |
| --- | --- |
| `backend/app/models/material.py` | `Material` ORM 모델과 제약 |
| `backend/app/models/__init__.py` | Alembic이 모델 metadata를 읽도록 export |
| `backend/app/schemas/materials.py` | 응답, 필터와 정규화 스키마 |
| `backend/app/api/materials.py` | HTTP 계약, 인증 의존성, status code |
| `backend/app/services/material_storage.py` | 경로 생성, 청크 저장, 형식 검사, 이동·정리 |
| `backend/app/main.py` | materials router 등록만 추가 |
| `backend/alembic/versions/0002_create_materials.py` | 테이블·제약·인덱스 migration |
| `backend/tests/test_materials.py` | API·권한·파일 정합성 테스트 |

### 10.2 의존성 주입과 테스트 격리

- 저장 서비스는 생성자나 함수 인자로 업로드 루트 `Path`를 받게 합니다.
- 운영 기본값은 `backend/uploads`, 테스트는 pytest의 `tmp_path`입니다.
- 테스트 때문에 새로운 비밀 환경변수를 만들지 않습니다.
- API 테스트는 테스트 DB와 임시 업로드 루트를 매 테스트마다 분리합니다.
- multipart 수신에 필요한 `python-multipart`가 현재 의존성에 없으므로 구현 시 버전을 고정해 추가합니다.

## 11. 프런트엔드 설계

### 11.1 상태

`MaterialsPage`는 최소한 다음 상태를 구분합니다.

- `title`, `memo`, `selectedFile`
- `filter: 'all' | 'image' | 'video'`
- `items`, `counts`
- `isLoading`, `isSubmitting`, `deletingId`
- 필드별 검증 오류, 조회 오류, 저장 오류와 성공 안내

페이지 진입 시 현재 필터 목록을 조회합니다. 필터 변경 시 새 목록을 요청하며 이전 요청보다 늦게 끝난 응답이 최신 상태를 덮지 않도록 `AbortController` 또는 요청 식별자를 사용합니다.

### 11.2 파일 선택

- `<input type="file" accept="image/png,image/jpeg,video/mp4">`를 사용하고 `multiple`을 두지 않습니다.
- 선택 즉시 파일명, 종류와 읽기 쉬운 크기를 표시합니다.
- 브라우저에서 확장자·MIME·크기를 사전 검사하지만 서버 검증이 최종 기준입니다.
- 잘못된 파일은 성공 상태로 보이지 않게 하고 업로드 버튼을 비활성화합니다.
- 같은 파일을 다시 선택할 수 있도록 선택 해제 때 input value도 초기화합니다.

### 11.3 API 모듈

`frontend/src/api/materials.ts`와 `frontend/src/types/materials.ts`를 별도로 둡니다.

- 현재 `apiRequest`는 모든 요청에 JSON `Content-Type`을 기본 지정하므로 multipart 업로드에 그대로 사용하지 않습니다.
- 업로드 함수는 `FormData`를 사용하고 `Content-Type`을 직접 지정하지 않아 브라우저가 boundary를 설정하게 합니다.
- 모든 자료 API 요청은 `credentials: 'include'`를 유지합니다.
- 공통 오류 파싱은 기존 `ApiError`·`readApiError`와 호환되도록 작은 공통 fetch helper 분리를 검토합니다.
- 원본 보기는 인증 포함 fetch로 Blob을 받은 뒤 임시 object URL을 새 탭에서 열고 URL을 해제합니다. API 오류를 실제 파일처럼 열지 않습니다.

### 11.4 화면 동작

- 최초 조회 중에는 로딩 상태, 실패 시에는 오류와 다시 시도 버튼을 표시합니다.
- 실제 목록이 비었을 때 빈 상태를 표시하며 예시 자료를 대신 노출하지 않습니다.
- 등록 성공 시에만 입력·선택 파일을 초기화하고 새 항목을 최신 목록에 반영합니다.
- 등록 실패 시 제목과 메모를 유지합니다. 브라우저 보안상 파일 선택 유지 여부에 의존하지 않고 다시 선택이 필요할 수 있음을 안내합니다.
- 삭제 전 확인을 받고, 진행 중인 항목의 버튼만 비활성화합니다.
- 삭제 성공 후 목록과 counts를 함께 갱신합니다.
- AI 영역은 계속 “연결 예정” 상태로 두고 실제 저장 성공처럼 보이는 동작을 만들지 않습니다.
- 기존 페이지 전용 CSS 범위 안에서 스타일을 유지해 다른 화면에 영향을 주지 않습니다.

### 11.5 접근성

- 파일 선택, 필터, 원본 보기와 삭제 버튼에 명확한 접근 가능한 이름을 둡니다.
- 입력 오류는 해당 필드와 `aria-describedby`로 연결합니다.
- 저장 성공·실패 메시지는 적절한 live region으로 알립니다.
- 로딩 또는 전송 중에는 중복 제출을 막되 키보드 포커스를 잃지 않게 합니다.

## 12. 보안 설계

| 위협 | 대응 |
| --- | --- |
| IDOR | 모든 단건 쿼리에 `id + current_user.id` 사용, 타인 자료도 404 |
| 경로 순회 | UUID 저장명, 상대 경로만 DB 저장, `resolve()` 포함 관계 검사 |
| MIME 위조 | 확장자·선언 MIME·실제 서명 일치 검사, `nosniff` |
| 대용량 업로드 | 청크 단위 제한, 한계 초과 즉시 중단·임시 파일 삭제 |
| 공개 파일 노출 | 정적 mount 금지, 인증 API만 파일 반환 |
| XSS·헤더 삽입 | 원본 파일명 제어문자 제거, Content-Disposition 안전 인코딩 |
| 사용자 열거 | 타인 자료와 없는 자료를 같은 404로 처리 |
| 민감정보 로그 | 파일 내용, 메모, 원본 파일명, 세션 쿠키와 절대 경로 로깅 금지 |
| CSRF | 기존 세션 쿠키의 SameSite·Origin 정책을 유지하고, 배포 시 허용 Origin을 제한 |

쿠키 인증을 사용하는 변경 요청이므로 기존 쿠키 정책과 CORS `allow_credentials` 설정을 회귀 테스트합니다. 향후 프런트와 API가 서로 다른 site로 배포되어 쿠키 정책이 바뀌면 별도 CSRF 토큰 설계를 선행합니다.

## 13. 테스트 설계

### 13.1 모델·마이그레이션

- 빈 SQLite3 DB에서 `upgrade head`, `downgrade`, 재-upgrade가 성공합니다.
- PostgreSQL 방언 SQL에 예상 테이블, 외래 키, check와 인덱스가 생성됩니다.
- 기존 `users`, `auth_sessions` 구조와 데이터가 유지됩니다.
- 허용하지 않은 MIME, 0 byte와 중복 `stored_path`가 DB 제약에서도 거절됩니다.

### 13.2 등록 API

- 제목 1자·100자 성공, 공백뿐·101자 실패
- 제목 앞뒤 공백 제거 확인
- 메모 없음·빈 값·1,000자 성공, 1,001자 실패
- PNG·JPG 5MiB, MP4 30MiB 성공
- 각 한계보다 1 byte 큰 파일은 413
- `.jpg`와 `.jpeg`가 `image/jpeg`로 저장됨
- 파일 누락, 빈 파일, 복수 `file` part 실패
- 확장자·MIME·실제 서명 불일치 실패
- 인증 없음 401
- DB commit 실패와 저장 실패 때 DB·tmp·최종 파일 잔여물이 없음

### 13.3 조회와 원본

- 사용자 A 목록에 사용자 B 자료가 없음
- 최신순과 같은 시각의 ID 역순이 안정적임
- all/image/video 필터와 counts가 정확함
- 빈 목록과 잘못된 필터 응답
- 각 형식의 `Content-Type`, `Content-Disposition`, 보안·cache header 확인
- 다른 사용자 ID와 없는 ID가 같은 404
- 루트 밖 경로, 심볼릭 링크와 파일 유실 상황에서 외부 파일이 노출되지 않음

### 13.4 삭제

- 본인 파일과 DB 행이 모두 제거되고 204
- 타인·없는 자료 404, 아무 파일도 변경되지 않음
- DB commit 실패 때 격리 파일이 복원되고 DB 행 유지
- 실제 파일이 이미 없을 때 DB 행 정리 정책 확인
- 업로드 루트 밖 경로는 건드리지 않고 실패

### 13.5 프런트엔드

- 허용 파일 선택 정보와 제한 안내
- 잘못된 파일, 제목·메모 길이에서 제출 차단
- FormData 전송 시 수동 `Content-Type`이 붙지 않음
- 로딩·빈 목록·조회 실패·재시도 상태 구분
- 등록 성공 후 초기화, 실패 후 제목·메모 유지
- 필터 변경, 원본 Blob 열기, 삭제 확인과 목록 갱신
- 디자인 예시 항목을 실제 자료로 표시하지 않음
- 기존 로그인 보호와 대시보드 라우팅 회귀 테스트

### 13.6 단계별 검증 명령 원칙

- 각 개발 단계에서 관련 단위 테스트를 먼저 실행합니다.
- 백엔드 변경이 끝나면 전체 pytest, 프런트엔드 연결이 끝나면 전체 테스트와 production build를 실행합니다.
- 실제 Supabase migration은 로컬 SQLite3와 PostgreSQL SQL 검토가 끝난 뒤 별도 적용합니다.
- 실제 브라우저 수동 확인은 로그인, 업로드, 필터, 원본 보기, 삭제와 새로고침 후 상태를 포함합니다.

## 14. 운영과 배포

- `backend/uploads`는 프로세스가 쓸 수 있고 재배포 후에도 유지되는 영속 디스크여야 합니다.
- 여러 FastAPI 인스턴스가 서로 다른 로컬 디스크를 사용하면 파일을 일관되게 제공할 수 없습니다. 이 구성에서는 단일 공유 디스크 인스턴스를 전제로 합니다.
- 조건을 충족하지 못하는 배포 환경에서는 구현을 배포하지 않고 Supabase Storage 같은 사설 오브젝트 저장소용 새 설계를 먼저 확정합니다.
- DB 백업만으로 파일 본문은 복원되지 않습니다. `materials` 메타정보와 uploads 디렉터리를 같은 시점 기준으로 백업해야 합니다.
- 디스크 쓰기 실패, 파일 유실, 보상 정리 실패를 구분해 로그로 남기되 사용자 입력 내용은 기록하지 않습니다.
- 오래된 `.tmp`·`.trash` 정리는 업로드 루트 안의 예상 파일명만 대상으로 하며 넓은 경로를 재귀 삭제하지 않습니다.

## 15. 구현 순서와 승인 기준

구현은 아래 다섯 Phase로 나눕니다. 한 번에 하나의 Phase만 진행하고, 해당 Phase의 완료 조건을 통과한 뒤 다음 Phase를 시작합니다.

| Phase | 주제 | 주요 결과 | 서버 데이터 변경 |
| --- | --- | --- | --- |
| 15-1 | 파일 선택 | 실제 파일 input과 브라우저 사전 검증 | 없음 |
| 15-2 | 테이블 준비 | `materials` 모델·migration·저장소 골격 | 테이블 추가 |
| 15-3 | 업로드 API | 검증된 파일과 메타정보 등록 | 파일·행 생성 |
| 15-4 | 조회·삭제 API | 내 목록·원본 보기·안전한 삭제 | 조회·행/파일 삭제 |
| 15-5 | 화면 연결 | `/materials` 전체 사용자 흐름 | API를 통한 실제 동작 |

### 15.1 Phase 15-1: 파일 선택

#### 목표

현재 비활성 상태인 `/materials`의 파일 선택 영역을 실제 단일 파일 input과 연결합니다. 서버 저장은 하지 않으며, 사용자가 선택 파일과 제한을 명확히 확인할 수 있는 상태까지만 완성합니다.

#### 선행 조건

- 기존 `/materials` 보호 경로와 페이지 전용 CSS가 정상 동작해야 합니다.
- 기존 제목·메모 입력과 디자인 확인용 목록은 이 Phase에서 제거하지 않습니다.
- 백엔드, DB, 환경변수는 변경하지 않습니다.

#### 구현 항목

1. 숨김 `<input type="file">`와 기존 파일 선택 버튼을 연결합니다.
2. `multiple` 없이 파일 한 개만 선택하게 합니다.
3. `accept="image/png,image/jpeg,video/mp4"`를 지정합니다.
4. 선택한 파일명, MIME 종류와 읽기 쉬운 크기를 표시합니다.
5. `.png`, `.jpg`, `.jpeg`, `.mp4` 외 확장자와 브라우저가 알려준 MIME 불일치를 안내합니다.
6. PNG·JPG 5MiB, MP4 30MiB 초과를 브라우저에서 먼저 안내합니다.
7. 선택 해제 기능을 제공하고 같은 파일을 다시 선택할 수 있게 input 값을 초기화합니다.
8. 제목, 메모와 선택 파일이 클라이언트 조건을 만족할 때만 업로드 버튼의 시각적 활성 상태를 준비합니다.
9. API를 호출하지 않으며 저장 성공 메시지를 표시하지 않습니다. 버튼 안내는 계속 “다음 단계에서 연결” 상태로 둡니다.

#### 예상 변경 파일

- `frontend/src/pages/MaterialsPage.tsx`
- `frontend/src/pages/MaterialsPage.css`
- `frontend/src/App.test.tsx` 또는 자료함 페이지 전용 테스트

#### 테스트

- 파일 input에 `multiple`이 없고 허용 MIME의 `accept`가 설정되어 있는지 확인합니다.
- PNG, JPG, JPEG와 MP4 선택 정보가 올바르게 표시되는지 확인합니다.
- 허용하지 않은 형식과 크기 초과 파일에 오류가 표시되는지 확인합니다.
- 5MiB 이미지와 30MiB 영상은 클라이언트 검사에서 허용되는지 확인합니다.
- 파일 선택 해제와 같은 파일 재선택을 확인합니다.
- 파일 선택만으로 API 요청이나 저장 성공 안내가 발생하지 않는지 확인합니다.
- 기존 프런트엔드 전체 테스트와 production build를 실행합니다.

#### 완료 조건

- 실제 단일 파일을 선택·확인·해제할 수 있습니다.
- 잘못된 파일을 사용자가 제출 전에 알 수 있습니다.
- 서버와 DB에는 어떤 변경도 발생하지 않습니다.
- 기존 화면 이동, 로그인 보호와 다른 페이지가 회귀하지 않습니다.

### 15.2 Phase 15-2: 테이블 준비

#### 목표

파일 메타정보를 저장할 `materials` 테이블과 안전한 파일 저장 서비스의 기반을 만듭니다. 이 Phase에서는 HTTP 자료 API를 공개하지 않습니다.

#### 선행 조건

- Phase 15-1이 완료되어야 합니다.
- 현재 Alembic head와 Supabase PostgreSQL 연결 기준을 확인합니다.
- 자동 테스트가 임시 SQLite3를 사용하고 있는지 확인합니다.

#### 구현 항목

1. 5장의 설계대로 `Material` SQLAlchemy 모델을 추가합니다.
2. `User.materials` 관계와 `user_id`의 `ON DELETE CASCADE`를 설정합니다.
3. MIME과 양수 크기 check, 고유 저장 경로와 사용자별 최신순 인덱스를 추가합니다.
4. Alembic migration으로 `materials` 테이블만 추가합니다.
5. Alembic metadata가 새 모델을 인식하도록 모델 export를 연결합니다.
6. 저장 서비스가 주입받은 업로드 루트를 안전하게 해석하고 필요한 하위 폴더를 준비하게 합니다.
7. 운영 기본 루트는 `backend/uploads`, 테스트 루트는 pytest `tmp_path`로 분리합니다.
8. `backend/uploads`의 실제 파일과 임시·격리 파일이 Git에 포함되지 않도록 ignore 규칙을 추가합니다.
9. 아직 등록·목록·원본·삭제 라우터는 추가하지 않습니다.

#### 예상 변경 파일

- `backend/app/models/material.py`
- `backend/app/models/__init__.py`
- `backend/app/models/user.py`
- `backend/app/services/material_storage.py`
- `backend/alembic/versions/0002_create_materials.py`
- `.gitignore` 또는 `backend/uploads/.gitignore`
- 모델·migration 테스트

#### 테스트

- 임시 SQLite3에서 `upgrade head → downgrade → upgrade head`를 확인합니다.
- PostgreSQL 방언으로 생성한 SQL에 테이블, 외래 키, check와 인덱스가 있는지 확인합니다.
- 기존 `users`, `auth_sessions` 테이블이 변경되지 않는지 확인합니다.
- 잘못된 MIME, 0 byte와 중복 `stored_path`가 DB 제약에서 거절되는지 확인합니다.
- 테스트 저장 루트가 실제 `backend/uploads`를 사용하지 않는지 확인합니다.
- 업로드 루트 밖 경로와 예상하지 않은 파일명을 저장 서비스가 거절하는지 확인합니다.

#### 완료 조건

- 모델과 migration이 PostgreSQL과 SQLite3 양쪽에서 호환됩니다.
- 기존 테이블과 데이터에 손실이 없습니다.
- 테스트가 실제 업로드 폴더를 오염시키지 않습니다.
- migration 적용·복구 절차가 확인되기 전에는 Phase 15-3으로 넘어가지 않습니다.

### 15.3 Phase 15-3: 업로드 API

#### 목표

인증된 사용자가 제목, 선택 메모와 허용 파일 한 개를 등록할 수 있게 합니다. 파일과 DB 메타정보가 모두 저장된 경우에만 성공을 반환합니다.

#### 선행 조건

- Phase 15-2의 migration과 저장 서비스 기반이 완료되어야 합니다.
- 실행 환경에서 `backend/uploads` 쓰기 권한을 확인합니다.
- multipart 처리를 위해 필요한 패키지 버전을 확정합니다.

#### 구현 항목

1. `python-multipart`를 고정 버전으로 추가합니다.
2. `POST /api/materials` 라우터에 `Depends(get_current_user)`를 적용합니다.
3. `title`, `memo`, 단일 `file` part를 받는 multipart 계약을 구현합니다.
4. 제목 trim 후 1~100자, 메모 최대 1,000자와 빈 메모의 `NULL` 정규화를 적용합니다.
5. 파일 누락, 빈 파일과 복수 file part를 거절합니다.
6. 확장자, 선언 MIME과 실제 PNG·JPEG·MP4 서명의 일치를 검사합니다.
7. 파일을 고정 청크로 `.tmp`에 쓰면서 실제 크기를 계산하고 한계 초과 즉시 중단합니다.
8. 검증 성공 후 UUID 이름의 최종 경로로 원자 이동하고 DB 행을 저장합니다.
9. DB commit 성공 뒤에만 `201 MaterialResponse`를 반환합니다.
10. 검증·파일·DB 실패 시 rollback하고 임시·최종 파일을 정리합니다.
11. 요청 본문의 작성자 값은 받지 않고 `current_user.id`만 저장합니다.

#### 예상 변경 파일

- `backend/requirements.txt`
- `backend/app/schemas/materials.py`
- `backend/app/api/materials.py`
- `backend/app/services/material_storage.py`
- `backend/app/main.py`
- `backend/tests/test_materials.py`

#### 테스트

- 제목 1자·100자 성공, 공백뿐·101자 실패와 trim 저장을 확인합니다.
- 메모 없음·빈 값·1,000자 성공, 1,001자 실패를 확인합니다.
- PNG·JPG 5MiB와 MP4 30MiB 성공, 각 한계보다 1 byte 큰 파일의 `413`을 확인합니다.
- `.jpg`와 `.jpeg`가 모두 `image/jpeg`로 저장되는지 확인합니다.
- 파일 누락, 빈 파일과 복수 part가 실패하는지 확인합니다.
- 확장자, MIME과 파일 서명을 각각 위조한 조합이 실패하는지 확인합니다.
- 인증 없는 요청이 `401`인지 확인합니다.
- DB commit 실패와 파일 쓰기 실패를 주입해 DB 행, `.tmp`, 최종 파일이 남지 않는지 확인합니다.
- 성공 응답에 `stored_path`와 절대 경로가 없는지 확인합니다.

#### 완료 조건

- 허용 자료는 파일과 메타정보가 함께 저장됩니다.
- 실패 요청은 저장 성공으로 응답하지 않습니다.
- 대표 실패 경로에서 고아 파일이나 고아 DB 행이 남지 않습니다.
- 업로드 API 테스트와 기존 백엔드 전체 테스트가 통과합니다.

### 15.4 Phase 15-4: 조회·삭제 API

#### 목표

사용자가 자신의 자료만 최신순으로 조회하고 원본을 열거나 삭제할 수 있게 합니다. 다른 사용자 자료의 존재 여부는 노출하지 않습니다.

#### 선행 조건

- Phase 15-3에서 실제 자료를 안전하게 등록할 수 있어야 합니다.
- 테스트에서 사용자 A와 사용자 B의 별도 로그인 세션을 만들 수 있어야 합니다.

#### 구현 항목

1. `GET /api/materials?kind=all|image|video`와 종류별 `counts`를 구현합니다.
2. 모든 목록·개수 쿼리에 `current_user.id` 조건을 포함합니다.
3. 목록을 `created_at DESC, id DESC`로 정렬하고 저장 경로는 반환하지 않습니다.
4. `GET /api/materials/{material_id}/file`에 ID와 사용자 ID의 동시 조건을 적용합니다.
5. 원본 응답에 검증된 `Content-Type`, 안전한 `Content-Disposition`, `private, no-store`, `nosniff`를 적용합니다.
6. 파일을 열기 전에 최종 경로가 업로드 루트 안인지 확인합니다.
7. `DELETE /api/materials/{material_id}`에 ID와 사용자 ID의 동시 조건을 적용합니다.
8. 삭제 파일을 `.trash`로 이동한 뒤 DB를 commit하고 최종 제거합니다.
9. DB 실패 시 파일을 복원하고, 최종 정리 실패 시 성공을 반환하지 않습니다.
10. 없는 자료와 다른 사용자 자료를 모두 `404`로 처리합니다.
11. 오래된 `.tmp`·`.trash`를 안전하게 정리할 제한된 정리 함수를 준비합니다.

#### 예상 변경 파일

- `backend/app/schemas/materials.py`
- `backend/app/api/materials.py`
- `backend/app/services/material_storage.py`
- `backend/tests/test_materials.py`

#### 테스트

- 사용자 A 목록과 counts에 사용자 B 자료가 포함되지 않는지 확인합니다.
- all/image/video 필터와 최신순·동일 시각 ID 역순을 확인합니다.
- 지원하지 않는 필터가 `422`인지 확인합니다.
- PNG·JPG·MP4 원본의 응답 header를 확인합니다.
- 다른 사용자 ID와 없는 ID가 모두 같은 `404`인지 확인합니다.
- 업로드 루트 밖 경로, 경로 조작과 심볼릭 링크 접근이 차단되는지 확인합니다.
- 삭제 성공 뒤 DB 행과 파일이 모두 없어지는지 확인합니다.
- DB 삭제 실패 때 파일이 복원되는지 확인합니다.
- 실제 파일 유실과 최종 격리 파일 정리 실패 정책을 확인합니다.

#### 완료 조건

- 사용자 A와 B의 목록, 원본과 삭제 권한이 완전히 분리됩니다.
- 저장 경로나 다른 사용자 자료의 존재 여부가 응답에 노출되지 않습니다.
- 삭제 성공은 DB와 파일 처리 기준을 충족할 때만 반환됩니다.
- 자료 API 전체 테스트와 기존 백엔드 전체 테스트가 통과합니다.

### 15.5 Phase 15-5: 화면 연결

#### 목표

기존 `/materials` 디자인을 유지하면서 디자인 확인용 예시를 실제 자료 API로 교체하고 등록·목록·필터·원본 보기·삭제 흐름을 완성합니다.

#### 선행 조건

- Phase 15-3과 15-4의 네 API가 확정된 계약대로 동작해야 합니다.
- 기존 로그인, `/materials` 보호 경로와 `AuthProvider`가 정상이어야 합니다.

#### 구현 항목

1. 자료 타입과 등록·목록·원본·삭제 API 모듈을 추가합니다.
2. 업로드는 `FormData` 전용 함수로 구현하고 `Content-Type`을 직접 지정하지 않습니다.
3. 모든 요청에 `credentials: 'include'`를 유지합니다.
4. 예시 목록을 제거하고 로딩, 실제 목록, 빈 상태, 실패와 재시도를 구분합니다.
5. 필터를 목록 API와 연결하고 늦게 도착한 이전 응답이 최신 필터를 덮지 않게 합니다.
6. 서버 `201` 뒤에만 성공 안내, 폼 초기화와 목록·counts 갱신을 수행합니다.
7. 실패 시 제목과 메모를 유지하고 다시 시도할 수 있게 합니다.
8. 원본은 인증 포함 fetch로 Blob을 받은 뒤 임시 object URL로 엽니다.
9. 삭제 전 확인을 받고 성공 후 목록과 counts를 함께 갱신합니다.
10. 제출 또는 삭제 중 중복 요청을 막고 접근 가능한 상태 안내를 제공합니다.
11. AI 영역은 연결 예정 상태로 유지합니다.
12. 기존 페이지 전용 CSS와 작은 화면의 세로 배치를 유지합니다.
13. 선택한 PNG·JPG는 임시 Object URL로 미리보고 선택 해제·교체·페이지 종료 때 URL을 해제합니다.
14. 저장 이미지 썸네일은 인증된 원본 API를 사용하며 실패 시 형식 배지로 대체합니다. MP4는 목록 성능을 위해 영상 배지를 유지합니다.

#### 예상 변경 파일

- `frontend/src/types/materials.ts`
- `frontend/src/api/materials.ts`
- `frontend/src/pages/MaterialsPage.tsx`
- `frontend/src/pages/MaterialsPage.css`
- `frontend/src/App.test.tsx` 또는 자료함 통합 테스트

#### 테스트

- FormData 요청에 수동 multipart `Content-Type`이 붙지 않는지 확인합니다.
- 로딩, 빈 목록, 조회 실패와 재시도 상태를 확인합니다.
- 등록 성공 후 초기화와 실패 후 제목·메모 유지를 확인합니다.
- 필터 요청 경쟁 상황에서 최신 결과만 표시되는지 확인합니다.
- 원본 Blob 보기 실패를 실제 파일처럼 열지 않는지 확인합니다.
- 삭제 취소·진행·성공·실패 상태와 counts 갱신을 확인합니다.
- 새로고침 뒤 저장 자료가 다시 조회되는지 확인합니다.
- 360px 이상 작은 화면에서 등록 폼과 목록이 세로 배치되는지 확인합니다.
- 기존 로그인, 닉네임, 대시보드와 기록 화면 회귀 테스트를 실행합니다.
- 선택 이미지 미리보기와 저장 이미지 썸네일 URL, 미리보기 해제를 확인합니다.
- 프런트 전체 테스트·production build와 백엔드 전체 테스트를 실행합니다.
- 실제 로그인 브라우저에서 등록 → 필터 → 원본 보기 → 삭제를 수동 확인합니다.

#### 완료 조건

- `/materials`에서 실제 자료의 전체 흐름을 완료할 수 있습니다.
- 예시 데이터나 거짓 성공 안내가 남아 있지 않습니다.
- 로그아웃 사용자는 화면과 API에 접근할 수 없습니다.
- 데스크톱과 작은 화면에서 기존 디자인과 기능이 유지됩니다.
- 전체 자동 테스트, production build와 수동 브라우저 시나리오가 통과합니다.

### 15.6 Phase 운영 규칙

- 각 Phase 시작 전에 이전 Phase의 테스트 결과와 미해결 항목을 확인합니다.
- 한 Phase의 실패를 다음 Phase 구현으로 우회하지 않습니다.
- 각 Phase 완료 후 `docs/progress.md`에 변경 파일, 통과한 테스트, 미확인 항목과 다음 Phase를 기록합니다.
- 실제 Supabase migration은 Phase 15-2의 SQLite 왕복과 PostgreSQL SQL 검토가 끝난 뒤 적용합니다.
- Phase 15-3부터는 파일 시스템 실패와 DB 실패를 각각 강제로 재현하는 테스트를 포함합니다.
- 운영 영속 디스크 조건이 확인되지 않아도 로컬 구현·테스트는 진행할 수 있지만, 운영 배포 완료로 판단하지 않습니다.

## 16. 예상 변경 파일

```text
.gitignore
backend/
├─ requirements.txt
├─ alembic/versions/0002_create_materials.py
├─ app/
│  ├─ api/materials.py
│  ├─ models/material.py
│  ├─ models/__init__.py
│  ├─ schemas/materials.py
│  ├─ services/material_storage.py
│  └─ main.py
└─ tests/test_materials.py
frontend/src/
├─ api/materials.ts
├─ types/materials.ts
├─ pages/MaterialsPage.tsx
├─ pages/MaterialsPage.css
└─ 관련 테스트 파일
docs/progress.md
```

실제 구현 중 현재 구조에 이미 같은 역할의 파일이 있으면 중복 파일을 만들지 않고 기존 역할 분리를 따릅니다.

## 17. 완료 정의

- 제목, 메모와 허용 파일 한 개를 실제로 저장할 수 있습니다.
- 형식·크기·공백·길이 경계가 클라이언트와 서버에서 올바르게 처리됩니다.
- 파일과 메타정보 중 하나만 남는 대표 실패 경로가 자동 테스트로 방지됩니다.
- 사용자는 자신의 자료만 목록 조회, 원본 보기와 삭제를 할 수 있습니다.
- 업로드 디렉터리와 저장 경로가 외부에 공개되지 않습니다.
- `/materials`에 예시가 아닌 실제 데이터, 명확한 로딩·빈 상태·실패 상태가 표시됩니다.
- 기존 로그인, 대시보드와 기록 기능의 테스트가 계속 통과합니다.
- 백엔드 전체 테스트, 프런트엔드 전체 테스트와 production build가 통과합니다.
- 실제 배포 환경의 영속 디스크·쓰기 권한·단일/공유 디스크 조건을 확인합니다.

## 18. 구현 전 확인할 운영 결정

다음 항목은 기능 계약을 바꾸지 않지만 배포 전에 확인해야 합니다.

- 운영 서버가 `backend/uploads`에 영속 쓰기를 지원하는가?
- 서버가 여러 인스턴스라면 모든 인스턴스가 같은 파일을 읽는 공유 디스크가 있는가?
- DB와 파일 백업 및 복원 시점을 어떻게 맞출 것인가?

세 조건 중 앞의 두 조건을 충족하지 못하면 로컬 파일 저장 방식으로 운영 배포하지 않습니다. 다만 로컬 개발과 단일 서버 검증은 이 SDD 그대로 진행할 수 있습니다.
