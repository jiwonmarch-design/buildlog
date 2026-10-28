import { cleanup, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import App from './App'
import { AuthProvider } from './auth/AuthContext'

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

function renderApp(path: string) {
  return render(<MemoryRouter initialEntries={[path]}><AuthProvider><App /></AuthProvider></MemoryRouter>)
}

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

describe('회원 화면', () => {
  it('로그인하지 않은 사용자를 로그인 화면으로 보낸다', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(jsonResponse({}, 401))
    renderApp('/')
    expect(await screen.findByRole('heading', { name: '로그인' })).toBeInTheDocument()
  })

  it('로그인 실패 시 이메일은 유지하고 비밀번호만 지운다', async () => {
    vi.spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(jsonResponse({}, 401))
      .mockResolvedValueOnce(jsonResponse({ detail: { message: '이메일 또는 비밀번호가 맞지 않습니다.' } }, 401))
    renderApp('/login')
    const user = userEvent.setup()
    const email = await screen.findByLabelText('이메일')
    const password = screen.getByLabelText('비밀번호')
    await user.type(email, 'student@example.com')
    await user.type(password, 'wrongpass')
    await user.click(screen.getByRole('button', { name: '로그인' }))
    expect(await screen.findByText('이메일 또는 비밀번호가 맞지 않습니다.')).toBeInTheDocument()
    expect(email).toHaveValue('student@example.com')
    expect(password).toHaveValue('')
  })

  it('회원가입 성공 후 로그인 화면을 보여준다', async () => {
    vi.spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(jsonResponse({}, 401))
      .mockResolvedValueOnce(jsonResponse({ id: 1, email: 'student@example.com', nickname: '학습자', is_admin: false }, 201))
    renderApp('/signup')
    const user = userEvent.setup()
    await user.type(await screen.findByLabelText('이메일'), 'student@example.com')
    await user.type(screen.getByLabelText(/^비밀번호/), 'password123')
    await user.type(screen.getByLabelText(/^닉네임/), '학습자')
    await user.click(screen.getByRole('button', { name: '회원가입' }))
    await waitFor(() => expect(screen.getByRole('heading', { name: '로그인' })).toBeInTheDocument())
    expect(screen.getByText('회원가입이 완료되었습니다. 로그인해주세요.')).toBeInTheDocument()
  })

  it('대시보드 예시 데이터를 보여주고 할 일을 화면 안에서 완료한다', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(jsonResponse({
      id: 1,
      email: 'student@example.com',
      nickname: '학습자',
      is_admin: false,
    }))
    renderApp('/dashboard')
    const user = userEvent.setup()

    expect(await screen.findByRole('heading', { name: '학습자님, 차곡차곡 쌓이고 있어요' })).toBeInTheDocument()
    expect(screen.getByText('학습자', { selector: '.dashboard-account-copy strong' })).toBeInTheDocument()
    expect(screen.getByText('학', { selector: '.dashboard-avatar' })).toBeInTheDocument()
    expect(screen.queryByText('이월')).not.toBeInTheDocument()
    expect(screen.getByText('24')).toBeInTheDocument()
    expect(screen.getByText('4', { selector: '.dashboard-summary-card strong' })).toBeInTheDocument()
    expect(screen.getByText('2')).toBeInTheDocument()

    await user.click(screen.getByRole('checkbox', { name: 'Figma 대시보드 디자인 살펴보기' }))
    expect(screen.getByText('3', { selector: '.dashboard-summary-card strong' })).toBeInTheDocument()
    expect(screen.getByText('9 / 12')).toBeInTheDocument()
  })

  it('학습 자료함에서 실제 목록을 필터링하고 업로드 입력을 준비한다', async () => {
    const imageMaterial = {
      id: 1,
      title: 'REST API 핵심 정리',
      memo: '수업 캡처',
      original_filename: 'api.png',
      media_type: 'image/png',
      media_kind: 'image',
      size_bytes: 1200,
      created_at: '2026-10-20T00:00:00Z',
      file_url: '/api/materials/1/file',
      analysis_status: 'succeeded' as const,
      ai_summary: 'REST API의 요청과 응답 흐름을 정리한 자료입니다.',
      ai_details: { details: '상세 요약', key_points: ['HTTP 메서드'], limitations: [] },
      analysis_model: 'gpt-6-luna',
      analysis_prompt_version: 'material-analysis-v1',
      analysis_started_at: '2026-10-20T00:00:01Z',
      analysis_completed_at: '2026-10-20T00:00:02Z',
    }
    const videoMaterial = {
      ...imageMaterial,
      id: 2,
      title: '회원가입 동작 확인',
      memo: '실습 영상',
      original_filename: 'signup.mp4',
      media_type: 'video/mp4',
      media_kind: 'video',
      size_bytes: 12_400_000,
      file_url: '/api/materials/2/file',
    }
    vi.spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(jsonResponse({
        id: 1,
        email: 'student@example.com',
        nickname: '학습자',
        is_admin: false,
      }))
      .mockResolvedValueOnce(jsonResponse({
        items: [imageMaterial, videoMaterial],
        counts: { all: 2, image: 1, video: 1 },
      }))
      .mockResolvedValueOnce(jsonResponse({
        items: [videoMaterial],
        counts: { all: 2, image: 1, video: 1 },
      }))
    renderApp('/materials')
    const user = userEvent.setup()

    expect(await screen.findByRole('heading', { name: '학습 자료함' })).toBeInTheDocument()
    expect(await screen.findByText('REST API 핵심 정리')).toBeInTheDocument()
    expect(screen.getByRole('img', { name: 'REST API 핵심 정리 썸네일' })).toHaveAttribute(
      'src',
      'http://localhost:8000/api/materials/1/file',
    )
    expect(screen.queryByText('디자인 확인용 예시')).not.toBeInTheDocument()
    const input = document.querySelector('input[type="file"]') as HTMLInputElement
    expect(input).toHaveAttribute('accept', 'image/png,image/jpeg,video/mp4')
    expect(input).not.toHaveAttribute('multiple')
    expect(screen.getByRole('button', { name: '자료 업로드' })).toBeDisabled()
    expect(screen.getByText('자동 분석 사용 중')).toBeInTheDocument()
    expect(screen.getAllByText('REST API의 요청과 응답 흐름을 정리한 자료입니다.')).toHaveLength(2)
    expect(screen.getAllByRole('button', { name: '삭제' })).toHaveLength(2)

    const image = new File(['image'], 'note.png', { type: 'image/png' })
    await user.upload(input, image)
    expect(screen.getByText('note.png')).toBeInTheDocument()
    expect(screen.getByRole('img', { name: '선택한 이미지 미리보기' })).toHaveAttribute(
      'src',
      'blob:material-preview',
    )
    await user.type(screen.getByLabelText('자료 제목'), '새 자료')
    expect(screen.getByRole('button', { name: '자료 업로드' })).toBeEnabled()
    expect(screen.getByRole('button', { name: '선택 해제' })).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: '선택 해제' }))
    expect(screen.queryByText('note.png')).not.toBeInTheDocument()
    expect(screen.queryByRole('img', { name: '선택한 이미지 미리보기' })).not.toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: '영상 1' }))
    expect(await screen.findByText('회원가입 동작 확인')).toBeInTheDocument()
    expect(screen.queryByText('REST API 핵심 정리')).not.toBeInTheDocument()
  })

  it('학습 자료를 multipart로 등록하고 성공 뒤 실제 목록을 갱신한다', async () => {
    const createdMaterial = {
      id: 7,
      title: '새 자료',
      memo: null,
      original_filename: 'note.png',
      media_type: 'image/png',
      media_kind: 'image',
      size_bytes: 13,
      created_at: '2026-10-27T00:00:00Z',
      file_url: '/api/materials/7/file',
      analysis_status: 'pending' as const,
      ai_summary: null,
      ai_details: null,
      analysis_model: null,
      analysis_prompt_version: null,
      analysis_started_at: null,
      analysis_completed_at: null,
    }
    const fetchMock = vi.spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(jsonResponse({
        id: 1,
        email: 'student@example.com',
        nickname: '학습자',
        is_admin: false,
      }))
      .mockResolvedValueOnce(jsonResponse({ items: [], counts: { all: 0, image: 0, video: 0 } }))
      .mockResolvedValueOnce(jsonResponse(createdMaterial, 201))
      .mockResolvedValueOnce(jsonResponse({
        items: [createdMaterial],
        counts: { all: 1, image: 1, video: 0 },
      }))

    renderApp('/materials')
    const user = userEvent.setup()
    expect(await screen.findByText('아직 저장한 자료가 없습니다.')).toBeInTheDocument()
    await user.type(screen.getByLabelText('자료 제목'), '새 자료')
    const input = document.querySelector('input[type="file"]') as HTMLInputElement
    await user.upload(input, new File(['png-content'], 'note.png', { type: 'image/png' }))
    await user.click(screen.getByRole('button', { name: '자료 업로드' }))

    expect(await screen.findByText('자료를 등록했고 AI 분석을 시작했습니다.')).toBeInTheDocument()
    expect(await screen.findByRole('heading', { name: '새 자료' })).toBeInTheDocument()
    const uploadOptions = fetchMock.mock.calls[2][1]
    expect(uploadOptions?.body).toBeInstanceOf(FormData)
    expect(uploadOptions?.headers).toBeUndefined()
    expect(screen.getByLabelText('자료 제목')).toHaveValue('')
  })
})
