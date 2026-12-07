import { lazy, Suspense, type ReactNode } from 'react'
import { Navigate, Route, Routes, useLocation } from 'react-router-dom'
import Shell from './components/Shell'
import { Spinner } from './components/ui'
import { useAuth } from './lib/auth'
import Landing from './pages/Landing'
import { Login, Register } from './pages/Auth'

const Onboarding = lazy(() => import('./pages/Onboarding'))
const Home = lazy(() => import('./pages/Home'))
const Discover = lazy(() => import('./pages/Discover'))
const MovieDetail = lazy(() => import('./pages/MovieDetail'))
const Recommend = lazy(() => import('./pages/Recommend'))
const Friends = lazy(() => import('./pages/Friends'))
const Matches = lazy(() => import('./pages/Matches'))
const Messages = lazy(() => import('./pages/Messages'))
const Diary = lazy(() => import('./pages/Diary'))
const Profile = lazy(() => import('./pages/Profile'))
const Settings = lazy(() => import('./pages/Settings'))
const MatchDetail = lazy(() => import('./pages/MatchDetail'))

const Loading = () => (
  <div style={{ display: 'grid', placeItems: 'center', minHeight: '60vh' }}><Spinner /></div>
)

function Private({ children, allowNew }: { children: ReactNode; allowNew?: boolean }) {
  const { me, loading } = useAuth()
  const loc = useLocation()
  if (loading) return <Loading />
  if (!me) return <Navigate to="/login" replace state={{ from: loc.pathname }} />
  if (!me.onboarded && !allowNew) return <Navigate to="/onboarding" replace />
  return <>{children}</>
}

function PublicOnly({ children }: { children: ReactNode }) {
  const { me, loading } = useAuth()
  if (loading) return <Loading />
  if (me) return <Navigate to={me.onboarded ? '/home' : '/onboarding'} replace />
  return <>{children}</>
}

export default function App() {
  return (
    <Suspense fallback={<Loading />}>
      <Routes>
        <Route element={<Shell />}>
          <Route path="/" element={<PublicOnly><Landing /></PublicOnly>} />
          <Route path="/login" element={<PublicOnly><Login /></PublicOnly>} />
          <Route path="/register" element={<PublicOnly><Register /></PublicOnly>} />
          <Route path="/onboarding" element={<Private allowNew><Onboarding /></Private>} />
          <Route path="/home" element={<Private><Home /></Private>} />
          <Route path="/discover" element={<Private><Discover /></Private>} />
          <Route path="/movie/:id" element={<MovieDetail />} />
          <Route path="/recommend" element={<Private><Recommend /></Private>} />
          <Route path="/friends" element={<Private><Friends /></Private>} />
          <Route path="/matches" element={<Private><Matches /></Private>} />
          <Route path="/matches/:id" element={<Private><MatchDetail /></Private>} />
          <Route path="/messages" element={<Private><Messages /></Private>} />
          <Route path="/messages/:id" element={<Private><Messages /></Private>} />
          <Route path="/diary" element={<Private><Diary kind="watched" /></Private>} />
          <Route path="/watchlist" element={<Private><Diary kind="watchlist" /></Private>} />
          <Route path="/favorites" element={<Private><Diary kind="favorites" /></Private>} />
          <Route path="/lists" element={<Private><Diary kind="lists" /></Private>} />
          <Route path="/profile" element={<Private><Profile /></Private>} />
          <Route path="/u/:username" element={<Profile />} />
          <Route path="/settings" element={<Private allowNew><Settings /></Private>} />
          <Route path="*" element={<div className="container page"><h1>Bu sahne kesilmiş.</h1><p className="muted" style={{ marginTop: 12 }}>Aradığın sayfa bulunamadı.</p></div>} />
        </Route>
      </Routes>
    </Suspense>
  )
}
