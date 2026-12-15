// Ecranul contului: schimbarea parolei. După schimbare api-ul închide toate
// sesiunile contului, deci și pe aceasta: se intră din nou cu parola nouă.
import { type FormEvent, useState } from 'react'
import { Link } from 'react-router'
import { ApiError, api } from '@/api'
import { useAuth } from '@/auth-context'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Logo } from '@/Logo'

export function AccountScreen() {
  const { user, logout } = useAuth()
  const [error, setError] = useState<string | null>(null)
  const [sending, setSending] = useState(false)

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    const newPassword = String(form.get('new_password'))
    if (newPassword !== String(form.get('repeat_password'))) {
      setError('Parola nouă nu e la fel în cele două câmpuri.')
      return
    }
    setSending(true)
    setError(null)
    try {
      await api('/api/auth/password', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ current_password: String(form.get('current_password')), new_password: newPassword }),
      })
      window.alert('Parola a fost schimbată. Intră din nou cu parola nouă.')
      await logout()
    } catch (caught) {
      setError((caught as ApiError).message)
      setSending(false)
    }
  }

  return (
    <main className="flex min-h-screen items-center justify-center p-8">
      <div className="flex w-full max-w-[400px] flex-col gap-6">
        <div className="flex items-center justify-center gap-2.5">
          <Logo size={32} />
          <span className="text-xl font-semibold">Asistent documentar</span>
        </div>
        <form onSubmit={submit} className="flex flex-col gap-4 rounded-2xl border bg-background p-7">
          <div>
            <h1 className="text-[22px] font-semibold">Contul meu</h1>
            <p className="text-[13px] text-muted-foreground">
              {user!.display_name} · {user!.email}
            </p>
          </div>
          {error && (
            <div role="alert" className="rounded-lg bg-red-100 px-3 py-2.5 text-[13px] text-red-900">
              {error}
            </div>
          )}
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="current_password">Parola de acum</Label>
            <Input id="current_password" name="current_password" type="password" autoComplete="current-password" required className="h-11" />
          </div>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="new_password">Parola nouă, cel puțin 12 caractere</Label>
            <Input id="new_password" name="new_password" type="password" autoComplete="new-password" minLength={12} maxLength={128} required className="h-11" />
          </div>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="repeat_password">Parola nouă, încă o dată</Label>
            <Input id="repeat_password" name="repeat_password" type="password" autoComplete="new-password" required className="h-11" />
          </div>
          <Button type="submit" disabled={sending} className="mt-1 h-11 rounded-xl">
            {sending ? 'Se schimbă…' : 'Schimbă parola'}
          </Button>
        </form>
        <Link to="/" className="text-center text-[13px] text-muted-foreground hover:text-foreground">
          ← Înapoi la conversații
        </Link>
      </div>
    </main>
  )
}
