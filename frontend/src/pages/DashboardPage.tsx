import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useAuth } from '../auth/useAuth'
import './DashboardPage.css'

const studies = [
  {
    title: 'React 컴포넌트, 이제 조금 알 것 같아요',
    description: '화면을 작은 조각으로 나누고 다시 조합하는 방법을 배웠어요.',
    date: '오늘',
  },
  {
    title: 'FastAPI로 첫 API 만들기',
    description: 'GET과 POST의 차이를 직접 요청하며 확인했어요.',
    date: '어제',
  },
  {
    title: 'Supabase 연결 성공!',
    description: '내가 쓴 기록이 새로고침 후에도 그대로 남아 있어요.',
    date: '10월 18일',
  },
]

const taskLabels = [
  'Figma 대시보드 디자인 살펴보기',
  'MCP로 디자인 정보 읽어오기',
  'React 화면으로 구현하기',
  '실제 데이터 연결해보기',
]

type SummaryCardProps = {
  label: string
  value: number
  hint: string
}

function SummaryCard({ label, value, hint }: SummaryCardProps) {
  return (
    <article className="dashboard-summary-card">
      <p className="dashboard-summary-label">{label}</p>
      <strong>{value}</strong>
      <p>{hint}</p>
    </article>
  )
}

export function DashboardPage() {
  const { user } = useAuth()
  const [checkedTasks, setCheckedTasks] = useState<boolean[]>(() => taskLabels.map(() => false))
  const newlyCompleted = checkedTasks.filter(Boolean).length
  const remainingTasks = taskLabels.length - newlyCompleted
  const completedTasks = 8 + newlyCompleted
  const completionRate = Math.round((completedTasks / 12) * 100)

  function toggleTask(index: number) {
    setCheckedTasks((current) => current.map((checked, taskIndex) => (
      taskIndex === index ? !checked : checked
    )))
  }

  if (!user) return null

  const nicknameInitial = Array.from(user.nickname)[0] ?? ''

  return (
    <div className="dashboard-page">
      <aside className="dashboard-sidebar">
        <Link className="dashboard-brand" to="/" aria-label="BuildLog 홈">
          <span className="dashboard-brand-mark">b</span>
          <span>BuildLog</span>
        </Link>

        <p className="dashboard-workspace-label">MY WORKSPACE</p>
        <nav className="dashboard-nav" aria-label="대시보드 메뉴">
          <Link className="dashboard-nav-item dashboard-nav-item--active" to="/dashboard" aria-current="page">
            <span className="dashboard-nav-icon" aria-hidden="true">▦</span>
            대시보드
          </Link>
          <span className="dashboard-nav-item">
            <span className="dashboard-nav-icon" aria-hidden="true">▤</span>
            공부 기록
          </span>
          <span className="dashboard-nav-item">
            <span className="dashboard-nav-icon" aria-hidden="true">✓</span>
            할 일
          </span>
          <span className="dashboard-nav-item">
            <span className="dashboard-nav-icon" aria-hidden="true">!</span>
            오류 기록
          </span>
          <Link className="dashboard-nav-item" to="/materials">
            <span className="dashboard-nav-icon" aria-hidden="true">▣</span>
            학습 자료함
          </Link>
          <span className="dashboard-nav-item">
            <span className="dashboard-nav-icon" aria-hidden="true">↗</span>
            공개 기록
          </span>
        </nav>

        <Link className="dashboard-account" to="/settings">
          <span className="dashboard-avatar">{nicknameInitial}</span>
          <span className="dashboard-account-copy">
            <strong>{user.nickname}</strong>
            <small>계정 설정&nbsp;&nbsp;›</small>
          </span>
        </Link>
      </aside>

      <main className="dashboard-main">
        <div className="dashboard-topbar">
          <p>내 학습 한눈에 보기</p>
          <time dateTime="2026-10-20">2026. 10. 20&nbsp;&nbsp;화요일</time>
        </div>

        <section className="dashboard-greeting" aria-labelledby="dashboard-title">
          <div>
            <h1 id="dashboard-title">{user.nickname}님, 차곡차곡 쌓이고 있어요</h1>
            <p>오늘의 배움도 기록으로 남겨보세요.</p>
          </div>
          <button className="dashboard-study-button" type="button" aria-disabled="true" title="공부 기록 페이지 준비 중">
            +&nbsp;&nbsp;공부 기록 쓰기
          </button>
        </section>

        <section className="dashboard-summary-grid" aria-label="학습 요약">
          <SummaryCard label="공부 기록" value={24} hint="쌓아온 배움의 순간" />
          <SummaryCard label="남은 할 일" value={remainingTasks} hint="하나씩 완료해보세요" />
          <SummaryCard label="미해결 오류" value={2} hint="해결 과정도 소중한 기록이에요" />
        </section>

        <section className="dashboard-content-grid">
          <article className="dashboard-panel dashboard-studies">
            <div className="dashboard-panel-heading">
              <h2>최근 공부 기록</h2>
              <button type="button" aria-disabled="true">전체 보기&nbsp;&nbsp;›</button>
            </div>
            <div className="dashboard-study-list">
              {studies.map((study) => (
                <section className="dashboard-study" key={study.title}>
                  <div>
                    <h3>{study.title}</h3>
                    <time>{study.date}</time>
                  </div>
                  <p>{study.description}</p>
                </section>
              ))}
            </div>
          </article>

          <article className="dashboard-panel dashboard-tasks">
            <div className="dashboard-task-heading">
              <h2>남은 할 일</h2>
              <span>{remainingTasks}개</span>
            </div>
            <p className="dashboard-task-intro">작은 완료가 모여 큰 성장이 돼요.</p>
            <div className="dashboard-task-list">
              {taskLabels.map((label, index) => (
                <label className={checkedTasks[index] ? 'dashboard-task dashboard-task--checked' : 'dashboard-task'} key={label}>
                  <input
                    type="checkbox"
                    checked={checkedTasks[index]}
                    onChange={() => toggleTask(index)}
                  />
                  <span>{label}</span>
                </label>
              ))}
            </div>
            <button className="dashboard-task-footer" type="button" aria-disabled="true">
              할 일 관리하기&nbsp;&nbsp;→
            </button>
          </article>
        </section>

        <section className="dashboard-progress" aria-label="할 일 완료율">
          <div className="dashboard-progress-copy">
            <h2>잘하고 있어요. 벌써 {completedTasks}개 완료!</h2>
            <p>전체 할 일 12개 중 {completedTasks}개를 마쳤어요.</p>
          </div>
          <div className="dashboard-progress-visual">
            <div className="dashboard-progress-labels">
              <span>할 일 완료율</span>
              <strong>{completionRate}%</strong>
            </div>
            <div className="dashboard-progress-track" role="progressbar" aria-valuemin={0} aria-valuemax={12} aria-valuenow={completedTasks}>
              <span style={{ width: `${completionRate}%` }} />
            </div>
          </div>
          <strong className="dashboard-progress-total">{completedTasks} / 12</strong>
        </section>

        <footer className="dashboard-footer">
          <p>매일의 작은 기록, 내일의 큰 변화.</p>
          <p>수업용 예시 데이터</p>
        </footer>
      </main>
    </div>
  )
}
