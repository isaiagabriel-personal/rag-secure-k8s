// Bara din stânga: sigla, conversația nouă, lista conversațiilor și contul.
import { Link } from 'react-router'
import { cn } from 'cn'
import { useAuth } from '@/auth-context'
import { Button } from '@/components/ui/button'
import { Logo } from '@/Logo'
import type { ConversationSummary } from '@/types'

// Grupa în care intră o conversație, după ziua ultimei întrebări.
function group(updatedAt: string): string {
  const today = new Date()
  today.setHours(0, 0, 0, 0)
  const days = (today.getTime() - new Date(updatedAt).getTime()) / 86_400_000
  if (days <= 0) return 'Azi'
  if (days <= 7) return 'Ultimele 7 zile'
  return 'Mai vechi'
}

export function Sidebar({
  conversations,
  activeId,
}: {
  conversations: ConversationSummary[]
  activeId: string | null
}) {
  const { user, logout } = useAuth()
  const groups = new Map<string, ConversationSummary[]>()
  for (const conversation of conversations) {
    const name = group(conversation.updated_at)
    groups.set(name, [...(groups.get(name) ?? []), conversation])
  }
  return (
    <aside className="flex w-[280px] shrink-0 flex-col gap-5 border-r px-4 py-5">
      <div className="flex items-center gap-2.5 px-1">
        <Logo />
        <span className="text-lg font-semibold">Asistent documentar</span>
      </div>
      <Button asChild className="h-11 rounded-2xl">
        <Link to="/">+ Conversație nouă</Link>
      </Button>
      <nav aria-label="Conversații" className="flex min-h-0 flex-1 flex-col gap-0.5 overflow-y-auto">
        {[...groups].map(([name, items]) => (
          <div key={name} className="flex flex-col gap-0.5">
            <span className="px-2 pt-3 pb-1.5 text-xs font-semibold text-muted-foreground">{name}</span>
            {items.map((conversation) => (
              <Link
                key={conversation.id}
                to={`/c/${conversation.id}`}
                className={cn(
                  'truncate rounded-2xl px-2 py-2.5 text-sm',
                  conversation.id === activeId ? 'bg-muted font-medium' : 'hover:bg-muted',
                )}
              >
                {conversation.title}
              </Link>
            ))}
          </div>
        ))}
      </nav>
      <Link to="/kb" className="px-2 text-sm text-muted-foreground hover:text-foreground">
        Bazele de cunoștințe și documentele
      </Link>
      <div className="flex items-center gap-2.5 border-t px-2 pt-3.5">
        <span className="flex size-8 items-center justify-center rounded-full bg-marker text-[13px] font-semibold">
          {user!.display_name.slice(0, 2).toUpperCase()}
        </span>
        <Link to="/account" title="Contul meu" className="flex min-w-0 flex-1 flex-col text-[13px] leading-tight hover:underline">
          <span className="truncate font-medium">{user!.display_name}</span>
          <span className="truncate text-muted-foreground">{user!.email}</span>
        </Link>
        <Button variant="ghost" size="sm" onClick={logout}>
          Ieși
        </Button>
      </div>
    </aside>
  )
}
