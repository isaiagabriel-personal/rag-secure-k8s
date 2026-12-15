// Contul autentificat, pus la dispoziția oricărui ecran prin useAuth().
import { createContext, useContext } from 'react'

export type User = {
  id: string
  email: string
  display_name: string
  is_admin: boolean
}

export type Auth = {
  // null: nimeni nu e autentificat.
  user: User | null
  login: (email: string, password: string) => Promise<void>
  logout: () => Promise<void>
}

export const AuthContext = createContext<Auth | null>(null)

export function useAuth(): Auth {
  const auth = useContext(AuthContext)
  if (auth === null) throw new Error('useAuth se folosește doar în interiorul AuthProvider.')
  return auth
}
