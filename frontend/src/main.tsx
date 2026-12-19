import React, { lazy, Suspense } from 'react'
import ReactDOM from 'react-dom/client'
import { BrowserRouter, Route, Routes } from 'react-router-dom'
import './styles.css'
import { ToastHost } from './ui/toast'
import { STATIC_DEMO, STATIC_DEMO_NOTE } from './api/client'

if (STATIC_DEMO) document.documentElement.classList.add('static-demo')

// Separate chunks: the judge page (/judge) stays usable independently of the product bundle.
const ProductApp = lazy(() => import('./product/ProductApp'))
const JudgePage = lazy(() => import('./judge/JudgePage'))
const Loading = () => <div className="empty" style={{ paddingTop: 160 }}><div className="spinner" />加载中…</div>

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <BrowserRouter>
      {STATIC_DEMO && <div className="static-banner" role="note">{STATIC_DEMO_NOTE}</div>}
      <Suspense fallback={<Loading />}>
        <Routes>
          <Route path="/judge" element={<JudgePage />} />
          <Route path="*" element={<ProductApp />} />
        </Routes>
      </Suspense>
      <ToastHost />
    </BrowserRouter>
  </React.StrictMode>,
)
