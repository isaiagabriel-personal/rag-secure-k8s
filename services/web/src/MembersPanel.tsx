// Membrii unei baze de cunoștințe: adăugarea după adresa de email, schimbarea
// rolului și scoaterea. Îl vede doar proprietarul bazei sau un administrator.
import { useCallback, useEffect, useState } from 'react'
import { ApiError, api, apiJson } from '@/api'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'

type Member = {
  user_id: string
  email: string
  display_name: string
  role: 'owner' | 'editor' | 'reader'
}

// Rolurile care se pot da; owner nu se dă, baza are un singur proprietar.
type GivenRole = 'editor' | 'reader'

const SELECT_CLASS = 'h-9 rounded-xl border bg-background px-2 text-sm'

export function MembersPanel({ kbId }: { kbId: string }) {
  const [list, setList] = useState<{ kbId: string; members: Member[] } | null>(null)
  const [email, setEmail] = useState('')
  const [role, setRole] = useState<GivenRole>('reader')
  const [error, setError] = useState<string | null>(null)
  const members = list && list.kbId === kbId ? list.members : null

  const load = useCallback(() => {
    apiJson<{ members: Member[] }>(`/api/knowledge-bases/${kbId}/members`)
      .then((data) => setList({ kbId, members: data.members }))
      .catch((caught: ApiError) => setError(caught.message))
  }, [kbId])

  useEffect(() => {
    load()
  }, [load])

  // Adăugarea și schimbarea rolului folosesc aceeași rută: dacă adresa e deja
  // a unui membru, api-ul îi schimbă rolul.
  async function setMemberRole(memberEmail: string, memberRole: GivenRole) {
    setError(null)
    try {
      await apiJson(`/api/knowledge-bases/${kbId}/members`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email: memberEmail, role: memberRole }),
      })
      load()
      return true
    } catch (caught) {
      setError((caught as ApiError).message)
      return false
    }
  }

  async function remove(userId: string) {
    setError(null)
    try {
      await api(`/api/knowledge-bases/${kbId}/members/${userId}`, { method: 'DELETE' })
      load()
    } catch (caught) {
      setError((caught as ApiError).message)
    }
  }

  async function add(event: React.FormEvent) {
    event.preventDefault()
    if (email.trim() && (await setMemberRole(email.trim(), role))) setEmail('')
  }

  return (
    <section className="flex flex-col gap-4">
      <form onSubmit={add} className="flex gap-2">
        <Input
          type="email"
          aria-label="Adresa de email a membrului nou"
          placeholder="adresa@exemplu.ro"
          value={email}
          onChange={(event) => setEmail(event.target.value)}
          className="max-w-sm"
        />
        <select
          aria-label="Rolul membrului nou"
          className={SELECT_CLASS}
          value={role}
          onChange={(event) => setRole(event.target.value as GivenRole)}
        >
          <option value="reader">cititor</option>
          <option value="editor">editor</option>
        </select>
        <Button type="submit">Adaugă</Button>
      </form>

      {error && (
        <p role="alert" className="text-sm text-destructive">
          {error}
        </p>
      )}

      {members && (
        <table className="w-full text-sm">
          <thead className="text-xs text-muted-foreground">
            <tr className="border-b">
              <th className="py-2 font-semibold">Nume</th>
              <th className="py-2 font-semibold">Email</th>
              <th className="py-2 font-semibold">Rol</th>
              <th className="py-2 font-semibold">Acțiuni</th>
            </tr>
          </thead>
          <tbody>
            {members.map((member) => (
              <tr key={member.user_id} className="border-b">
                <td className="py-3 pr-4 font-medium">{member.display_name}</td>
                <td className="py-3 pr-4 text-muted-foreground">{member.email}</td>
                <td className="py-3 pr-4">
                  {member.role === 'owner' ? (
                    'proprietar'
                  ) : (
                    <select
                      aria-label={`Rolul lui ${member.display_name}`}
                      className={SELECT_CLASS}
                      value={member.role}
                      onChange={(event) => setMemberRole(member.email, event.target.value as GivenRole)}
                    >
                      <option value="reader">cititor</option>
                      <option value="editor">editor</option>
                    </select>
                  )}
                </td>
                <td className="py-3">
                  {member.role !== 'owner' && (
                    <Button variant="outline" size="sm" onClick={() => remove(member.user_id)}>
                      Scoate
                    </Button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  )
}
