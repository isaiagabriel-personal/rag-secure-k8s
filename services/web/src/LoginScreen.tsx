// Ecranul de autentificare: adresa, parola și mesajul de refuz.
import { type FormEvent, useState } from 'react'
import { useAuth } from '@/auth-context'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Logo } from '@/Logo'

export function LoginScreen() {
  const { login } = useAuth()
  const [error, setError] = useState<string | null>(null)
  const [sending, setSending] = useState(false)

  async function submit(event: FormEvent<HTMLFormElement>) {
    // Formularul nu reîncarcă pagina; trimitem noi datele.
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    setSending(true)
    setError(null)
    try {
      await login(String(form.get('email')), String(form.get('password')))
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Cererea nu a reușit.')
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
          <h1 className="mb-1 text-[22px] font-semibold">Intră în cont</h1>
          {error && (
            <div role="alert" className="rounded-lg bg-red-100 px-3 py-2.5 text-[13px] text-red-900">
              {error}
            </div>
          )}
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="email">Adresa de e-mail</Label>
            <Input id="email" name="email" type="email" autoComplete="username" required className="h-11" />
          </div>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="password">Parola</Label>
            <Input id="password" name="password" type="password" autoComplete="current-password" required className="h-11" />
          </div>
          <Button type="submit" disabled={sending} className="mt-1 h-11 rounded-xl">
            {sending ? 'Se verifică…' : 'Intră'}
          </Button>
        </form>
        <p className="text-center text-[13px] text-muted-foreground">
          Nu ai cont? Conturile le creează administratorul.
        </p>
      </div>
    </main>
  )
}
