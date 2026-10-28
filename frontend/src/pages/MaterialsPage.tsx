import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { createMaterial, deleteMaterial, fetchMaterialFile, listMaterials, requestMaterialAnalysis } from '../api/materials'
import { apiBaseUrl, readApiError } from '../api/client'
import { useAuth } from '../auth/useAuth'
import type { Material, MaterialCounts, MaterialFilter } from '../types/materials'
import './MaterialsPage.css'

const IMAGE_MAX_BYTES = 5 * 1024 * 1024
const VIDEO_MAX_BYTES = 30 * 1024 * 1024
const EMPTY_COUNTS: MaterialCounts = { all: 0, image: 0, video: 0 }
const allowedFileTypes = new Map([
  ['.png', 'image/png'],
  ['.jpg', 'image/jpeg'],
  ['.jpeg', 'image/jpeg'],
  ['.mp4', 'video/mp4'],
])

function formatFileSize(size: number) {
  return size >= 1024 * 1024
    ? `${(size / (1024 * 1024)).toFixed(1)} MiB`
    : `${Math.max(1, Math.ceil(size / 1024))} KiB`
}

function formatDate(value: string) {
  return new Intl.DateTimeFormat('ko-KR', {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  }).format(new Date(value))
}

function validateSelectedFile(file: File) {
  const extension = file.name.toLowerCase().match(/\.[^.]+$/)?.[0]
  const expectedType = extension ? allowedFileTypes.get(extension) : undefined
  if (!expectedType || file.type !== expectedType) {
    return 'PNG, JPG 또는 MP4 파일만 선택할 수 있습니다.'
  }
  const maxBytes = expectedType.startsWith('image/') ? IMAGE_MAX_BYTES : VIDEO_MAX_BYTES
  if (file.size === 0) return '빈 파일은 선택할 수 없습니다.'
  if (file.size > maxBytes) {
    return expectedType.startsWith('image/')
      ? '이미지는 최대 5MiB까지 선택할 수 있습니다.'
      : '영상은 최대 30MiB까지 선택할 수 있습니다.'
  }
  return null
}

function MaterialThumbnail({ material }: { material: Material }) {
  const [failed, setFailed] = useState(false)

  if (material.media_kind === 'image' && !failed) {
    return (
      <div className="materials-thumbnail materials-thumbnail--image">
        <img
          src={`${apiBaseUrl}${material.file_url}`}
          alt={`${material.title} 썸네일`}
          crossOrigin="use-credentials"
          loading="lazy"
          onError={() => setFailed(true)}
        />
      </div>
    )
  }

  return (
    <div className={`materials-thumbnail materials-thumbnail--${material.media_kind}`} aria-hidden="true">
      <strong>{material.media_kind === 'video' ? '▶' : 'IMG'}</strong>
      <span>{material.media_type.split('/')[1].toUpperCase()}</span>
    </div>
  )
}

const analysisCopy = {
  not_requested: '분석을 시작할 수 있어요.',
  pending: 'AI 분석을 기다리고 있어요.',
  processing: 'AI가 자료 내용을 분석하고 있어요.',
  succeeded: 'AI 분석이 완료됐어요.',
  failed: 'AI 분석을 완료하지 못했어요.',
} as const

function MaterialAnalysis({
  material,
  retrying,
  onRetry,
}: {
  material: Material
  retrying: boolean
  onRetry: () => void
}) {
  const status = material.analysis_status ?? 'not_requested'
  return (
    <section className={`materials-analysis materials-analysis--${status}`} aria-label={`${material.title} AI 분석`}>
      <div className="materials-analysis-heading">
        <strong>AI 요약</strong>
        <span>{analysisCopy[status]}</span>
      </div>
      {status === 'succeeded' && material.ai_summary && (
        <>
          <p className="materials-analysis-summary">{material.ai_summary}</p>
          {material.ai_details?.details ? (
            <p className="materials-analysis-details">{material.ai_details.details}</p>
          ) : null}
          {material.ai_details?.key_points?.length ? (
            <ul>{material.ai_details.key_points.map((point) => <li key={point}>{point}</li>)}</ul>
          ) : null}
          {material.ai_details?.limitations?.length ? (
            <p className="materials-analysis-limit">한계: {material.ai_details.limitations.join(' · ')}</p>
          ) : null}
        </>
      )}
      {(status === 'failed' || status === 'not_requested') && (
        <button type="button" disabled={retrying} onClick={onRetry}>
          {retrying ? '요청 중…' : 'AI 분석 다시 요청'}
        </button>
      )}
    </section>
  )
}

export function MaterialsPage() {
  const { user } = useAuth()
  const [filter, setFilter] = useState<MaterialFilter>('all')
  const [title, setTitle] = useState('')
  const [memo, setMemo] = useState('')
  const [selectedFile, setSelectedFile] = useState<File | null>(null)
  const [selectedPreviewUrl, setSelectedPreviewUrl] = useState<string | null>(null)
  const [fileError, setFileError] = useState<string | null>(null)
  const [materials, setMaterials] = useState<Material[]>([])
  const [counts, setCounts] = useState<MaterialCounts>(EMPTY_COUNTS)
  const [isLoading, setIsLoading] = useState(true)
  const [isSubmitting, setIsSubmitting] = useState(false)
  const [deletingId, setDeletingId] = useState<number | null>(null)
  const [retryingId, setRetryingId] = useState<number | null>(null)
  const [listError, setListError] = useState<string | null>(null)
  const [formMessage, setFormMessage] = useState<string | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)
  const [reloadKey, setReloadKey] = useState(0)
  const fileInputRef = useRef<HTMLInputElement>(null)
  const selectedPreviewUrlRef = useRef<string | null>(null)

  useEffect(() => () => {
    if (selectedPreviewUrlRef.current) URL.revokeObjectURL(selectedPreviewUrlRef.current)
  }, [])

  useEffect(() => {
    const controller = new AbortController()
    listMaterials(filter, controller.signal)
      .then((response) => {
        setMaterials(response.items)
        setCounts(response.counts)
      })
      .catch((error: unknown) => {
        if (error instanceof DOMException && error.name === 'AbortError') return
        setMaterials([])
        setListError(readApiError(error).message ?? '자료를 불러오지 못했습니다.')
      })
      .finally(() => {
        if (!controller.signal.aborted) setIsLoading(false)
      })
    return () => controller.abort()
  }, [filter, reloadKey])

  useEffect(() => {
    const hasActiveAnalysis = materials.some((material) => (
      material.analysis_status === 'pending' || material.analysis_status === 'processing'
    ))
    if (!hasActiveAnalysis) return

    let timer: number | undefined
    let stopped = false
    const controller = new AbortController()
    const poll = async () => {
      if (stopped) return
      if (document.visibilityState === 'visible') {
        try {
          const response = await listMaterials(filter, controller.signal)
          if (!stopped) {
            setMaterials(response.items)
            setCounts(response.counts)
          }
        } catch (error) {
          if (!(error instanceof DOMException && error.name === 'AbortError')) {
            timer = window.setTimeout(poll, 6000)
            return
          }
        }
      }
      timer = window.setTimeout(poll, 3000)
    }
    timer = window.setTimeout(poll, 3000)
    const onVisibilityChange = () => {
      if (document.visibilityState === 'visible') {
        if (timer) window.clearTimeout(timer)
        timer = window.setTimeout(poll, 0)
      }
    }
    document.addEventListener('visibilitychange', onVisibilityChange)
    return () => {
      stopped = true
      controller.abort()
      if (timer) window.clearTimeout(timer)
      document.removeEventListener('visibilitychange', onVisibilityChange)
    }
  }, [filter, materials])

  if (!user) return null

  const normalizedTitle = title.trim()
  const canSubmit = Boolean(
    normalizedTitle.length >= 1
    && normalizedTitle.length <= 100
    && memo.length <= 1000
    && selectedFile
    && !fileError
    && !isSubmitting,
  )

  function clearSelectedFile() {
    if (selectedPreviewUrlRef.current) {
      URL.revokeObjectURL(selectedPreviewUrlRef.current)
      selectedPreviewUrlRef.current = null
    }
    setSelectedFile(null)
    setSelectedPreviewUrl(null)
    setFileError(null)
    if (fileInputRef.current) fileInputRef.current.value = ''
  }

  function selectFile(file: File | null) {
    if (selectedPreviewUrlRef.current) {
      URL.revokeObjectURL(selectedPreviewUrlRef.current)
      selectedPreviewUrlRef.current = null
    }

    const error = file ? validateSelectedFile(file) : null
    const acceptedFile = error ? null : file
    const previewUrl = acceptedFile?.type.startsWith('image/')
      ? URL.createObjectURL(acceptedFile)
      : null
    selectedPreviewUrlRef.current = previewUrl
    setSelectedPreviewUrl(previewUrl)
    setSelectedFile(acceptedFile)
    setFileError(error)
  }

  function reloadMaterials() {
    setIsLoading(true)
    setListError(null)
    setReloadKey((value) => value + 1)
  }

  function changeFilter(nextFilter: MaterialFilter) {
    setIsLoading(true)
    setListError(null)
    setFilter(nextFilter)
  }

  async function handleSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!selectedFile || !canSubmit) return
    setIsSubmitting(true)
    setFormMessage(null)
    setActionError(null)
    try {
      await createMaterial({ title, memo, file: selectedFile })
      setTitle('')
      setMemo('')
      clearSelectedFile()
      setFormMessage('자료를 등록했고 AI 분석을 시작했습니다.')
      reloadMaterials()
    } catch (error) {
      setActionError(readApiError(error).message ?? '자료를 등록하지 못했습니다.')
    } finally {
      setIsSubmitting(false)
    }
  }

  async function handleOriginal(material: Material) {
    setActionError(null)
    try {
      const blob = await fetchMaterialFile(material.id)
      const objectUrl = URL.createObjectURL(blob)
      window.open(objectUrl, '_blank', 'noopener,noreferrer')
      window.setTimeout(() => URL.revokeObjectURL(objectUrl), 60_000)
    } catch (error) {
      setActionError(readApiError(error).message ?? '원본 파일을 열지 못했습니다.')
    }
  }

  async function handleDelete(material: Material) {
    if (!window.confirm(`‘${material.title}’ 자료를 삭제할까요?`)) return
    setDeletingId(material.id)
    setActionError(null)
    try {
      await deleteMaterial(material.id)
      reloadMaterials()
    } catch (error) {
      setActionError(readApiError(error).message ?? '자료를 삭제하지 못했습니다.')
    } finally {
      setDeletingId(null)
    }
  }

  async function handleRetryAnalysis(material: Material) {
    setRetryingId(material.id)
    setActionError(null)
    try {
      const updated = await requestMaterialAnalysis(material.id)
      setMaterials((current) => current.map((item) => (item.id === updated.id ? updated : item)))
    } catch (error) {
      setActionError(readApiError(error).message ?? 'AI 분석을 다시 요청하지 못했습니다.')
    } finally {
      setRetryingId(null)
    }
  }

  const filters: Array<{ value: MaterialFilter; label: string }> = [
    { value: 'all', label: `전체 ${counts.all}` },
    { value: 'image', label: `이미지 ${counts.image}` },
    { value: 'video', label: `영상 ${counts.video}` },
  ]

  return (
    <div className="materials-page">
      <aside className="materials-sidebar">
        <Link className="materials-brand" to="/" aria-label="BuildLog 홈">b&nbsp; BuildLog</Link>
        <p className="materials-workspace-label">MY WORKSPACE</p>
        <nav className="materials-nav" aria-label="학습 자료함 메뉴">
          <Link to="/dashboard">대시보드</Link>
          <span>공부 기록</span>
          <span>할 일</span>
          <span>오류 기록</span>
          <Link className="materials-nav-active" to="/materials" aria-current="page">학습 자료함</Link>
          <span>공개 기록</span>
        </nav>
        <section className="materials-private-note" aria-label="공개 범위 안내">
          <strong>나만의 학습 공간</strong>
          <p>올린 자료는<br />나에게만 보여요.</p>
        </section>
        <Link className="materials-account" to="/settings">{user.nickname}님&nbsp; · &nbsp;내 계정</Link>
      </aside>

      <main className="materials-main">
        <header className="materials-heading">
          <p className="materials-eyebrow">MY LEARNING LIBRARY</p>
          <h1>학습 자료함</h1>
          <p>캡처부터 실습 영상까지, 배운 순간을 한곳에 모아보세요.</p>
        </header>

        <div className="materials-workspace">
          <section className="materials-upload-panel" aria-labelledby="materials-upload-title">
            <h2 id="materials-upload-title">새 자료 등록</h2>
            <p className="materials-panel-description">기억하고 싶은 자료를 남겨보세요.</p>

            <form className="materials-form" onSubmit={handleSubmit}>
              <label>
                자료 제목
                <input type="text" placeholder="예: REST API 수업 정리" value={title} maxLength={100} required onChange={(event) => setTitle(event.target.value)} />
              </label>
              <label>
                메모&nbsp; · &nbsp;선택
                <textarea placeholder="어떤 내용인지 간단히 적어주세요." rows={2} value={memo} maxLength={1000} onChange={(event) => setMemo(event.target.value)} />
              </label>

              <div className="materials-file-area">
                {selectedPreviewUrl ? (
                  <img className="materials-selected-preview" src={selectedPreviewUrl} alt="선택한 이미지 미리보기" />
                ) : (
                  <span className="materials-upload-icon" aria-hidden="true">↑</span>
                )}
                <strong>{selectedFile ? selectedFile.name : '이미지 또는 영상을 선택하세요'}</strong>
                <p>{selectedFile ? `${selectedFile.type} · ${formatFileSize(selectedFile.size)}` : 'PNG · JPG 5MiB / MP4 30MiB'}</p>
                <input
                  className="materials-file-input"
                  ref={fileInputRef}
                  type="file"
                  accept="image/png,image/jpeg,video/mp4"
                  onChange={(event) => {
                    const file = event.target.files?.[0] ?? null
                    selectFile(file)
                  }}
                />
                <div className="materials-file-buttons">
                  <button type="button" onClick={() => fileInputRef.current?.click()}>파일 선택</button>
                  {selectedFile && <button className="materials-file-clear" type="button" onClick={clearSelectedFile}>선택 해제</button>}
                </div>
              </div>

              {fileError && <p className="materials-form-error" role="alert">{fileError}</p>}
              <p className="materials-file-note">자료당 파일 1개 · 나만 볼 수 있어요</p>
              <p className="materials-ai-notice">업로드한 파일은 내용 요약을 위해 OpenAI로 전송됩니다. 원본 저장은 AI 분석 성공 여부와 별개입니다.</p>
              <button className="materials-primary-button" type="submit" disabled={!canSubmit}>{isSubmitting ? '업로드 중…' : '자료 업로드'}</button>
              {formMessage && <p className="materials-form-success" role="status">{formMessage}</p>}
              {actionError && <p className="materials-form-error" role="alert">{actionError}</p>}
            </form>
          </section>

          <section className="materials-library" aria-labelledby="materials-library-title">
            <div className="materials-library-heading">
              <h2 id="materials-library-title">내 자료 <span>{counts.all}</span></h2>
            </div>
            <div className="materials-filters" aria-label="자료 종류 필터">
              {filters.map((item) => (
                <button className={filter === item.value ? 'materials-filter-active' : ''} type="button" aria-pressed={filter === item.value} onClick={() => changeFilter(item.value)} key={item.value}>{item.label}</button>
              ))}
            </div>

            <div className="materials-list" aria-live="polite" aria-busy={isLoading}>
              {isLoading && <p className="materials-list-state">자료를 불러오는 중입니다.</p>}
              {!isLoading && listError && (
                <div className="materials-list-state materials-list-error">
                  <p>{listError}</p>
                  <button type="button" onClick={reloadMaterials}>다시 시도</button>
                </div>
              )}
              {!isLoading && !listError && materials.length === 0 && <p className="materials-list-state">아직 저장한 자료가 없습니다.</p>}
              {!isLoading && !listError && materials.map((material) => (
                <article className="materials-card" key={material.id}>
                  <MaterialThumbnail material={material} />
                  <div className="materials-card-copy">
                    <h3>{material.title}</h3>
                    <p>{material.memo || material.original_filename} · {formatFileSize(material.size_bytes)}</p>
                    <div className="materials-card-actions">
                      <time dateTime={material.created_at}>{formatDate(material.created_at)}</time>
                      <span>·</span>
                      <button type="button" onClick={() => handleOriginal(material)}>원본 보기</button>
                      <span>·</span>
                      <button type="button" disabled={deletingId === material.id} onClick={() => handleDelete(material)}>{deletingId === material.id ? '삭제 중…' : '삭제'}</button>
                    </div>
                    <MaterialAnalysis
                      material={material}
                      retrying={retryingId === material.id}
                      onRetry={() => handleRetryAnalysis(material)}
                    />
                  </div>
                </article>
              ))}
            </div>
            <p className="materials-library-help">차곡차곡 쌓인 자료가 나만의 복습 노트가 됩니다.</p>
          </section>
        </div>

        <section className="materials-ai-preview materials-ai-preview--connected" aria-labelledby="materials-ai-title">
          <div>
            <h2 id="materials-ai-title">AI 학습 도우미</h2>
            <p>이미지와 영상의 대표 장면·음성을 읽고 핵심 학습 내용을 정리해요.</p>
            <small>AI가 틀릴 수 있으니 중요한 내용은 원본과 함께 확인하세요.</small>
          </div>
          <span className="materials-ai-connected">자동 분석 사용 중</span>
        </section>
        <p className="materials-disclaimer">등록한 자료는 로그인한 본인만 확인할 수 있습니다.</p>
      </main>
    </div>
  )
}
