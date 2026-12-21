import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './shared/styles/global.css'
import { AppRouter } from './app/Router'

const root = document.getElementById('root')!
createRoot(root).render(
  <StrictMode>
    <AppRouter />
  </StrictMode>,
)
