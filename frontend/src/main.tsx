import React from 'react'
import ReactDOM from 'react-dom/client'
import { BrowserRouter, Route, Routes } from 'react-router-dom'
import './styles.css'
import { ToastHost } from './ui/toast'
import ProductApp from './product/ProductApp'
import JudgePage from './judge/JudgePage'

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <BrowserRouter>
      <Routes>
        <Route path="/judge" element={<JudgePage />} />
        <Route path="*" element={<ProductApp />} />
      </Routes>
      <ToastHost />
    </BrowserRouter>
  </React.StrictMode>,
)
