// Punctul de pornire: React desenează aplicația în <div id="root"> din index.html.
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import App from '@/App'
import { AuthProvider } from '@/AuthProvider'
import '@/index.css'

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <AuthProvider>
      <App />
    </AuthProvider>
  </StrictMode>,
)
