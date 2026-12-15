// Ține minte cine e autentificat. La deschiderea paginii încearcă să continue
// sesiunea cu cookie-ul de reîmprospătare, fără să mai ceară parola.
import { type ReactNode, useEffect, useState } from 'react'
import * as client from '@/api'
import { AuthContext, type User } from '@/auth-context'

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null)
  // true cât timp verificăm dacă sesiunea veche mai e valabilă.
  const [checking, setChecking] = useState(true)

  useEffect(() => {
    client.onSessionEnded(() => setUser(null))
    client
      .refresh()
      .then((ok) => (ok ? client.apiJson<User>('/api/auth/me') : null))
      .then(setUser)
      .catch(() => setUser(null))
      .finally(() => setChecking(false))
  }, [])

  async function login(email: string, password: string) {
    await client.login(email, password)
    setUser(await client.apiJson<User>('/api/auth/me'))
  }

  async function logout() {
    await client.logout()
    setUser(null)
  }

  // Până aflăm răspunsul nu arătăm nimic, ca să nu clipească ecranul de login.
  if (checking) return null
  return <AuthContext value={{ user, login, logout }}>{children}</AuthContext>
}
