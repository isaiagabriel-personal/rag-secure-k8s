// Pagina aplicației: ecranul de login pentru cine nu e autentificat, altfel
// ecranele aplicației, fiecare la adresa lui.
import { BrowserRouter, Navigate, Route, Routes } from 'react-router'
import { AccountScreen } from '@/AccountScreen'
import { useAuth } from '@/auth-context'
import { ChatScreen } from '@/ChatScreen'
import { DocumentsScreen } from '@/DocumentsScreen'
import { LoginScreen } from '@/LoginScreen'

export default function App() {
  const { user } = useAuth()
  if (user === null) return <LoginScreen />
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/" element={<ChatScreen />} />
        <Route path="/c/:conversationId" element={<ChatScreen />} />
        <Route path="/kb" element={<DocumentsScreen />} />
        <Route path="/kb/:kbId" element={<DocumentsScreen />} />
        <Route path="/kb/:kbId/members" element={<DocumentsScreen />} />
        <Route path="/account" element={<AccountScreen />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </BrowserRouter>
  )
}
