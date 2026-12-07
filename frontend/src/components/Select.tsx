import { Check, ChevronDown } from 'lucide-react'
import { useCallback, useEffect, useId, useLayoutEffect, useRef, useState, type KeyboardEvent } from 'react'
import { createPortal } from 'react-dom'

export interface SelectOption<T extends string> {
  value: T
  label: string
}

interface Place {
  left: number
  top: number
  width: number
  maxHeight: number
  above: boolean
}

const GAP = 6
const LIST_MAX = 288

/**
 * A dropdown that matches the panel, in place of the browser's own white list. The list
 * opens in a layer above the page, so cards further down never cover it.
 */
export function Select<T extends string>({
  value,
  options,
  onChange,
  label,
  className = '',
}: {
  value: T
  options: readonly SelectOption<T>[]
  onChange: (value: T) => void
  /** Read out with the chosen option, since the visible label sits outside the button. */
  label?: string
  className?: string
}) {
  const [open, setOpen] = useState(false)
  const [active, setActive] = useState(0)
  const [place, setPlace] = useState<Place | null>(null)
  const button = useRef<HTMLButtonElement>(null)
  const list = useRef<HTMLUListElement>(null)
  const typed = useRef({ text: '', at: 0 })
  const id = useId()

  const selectedIndex = Math.max(
    0,
    options.findIndex((option) => option.value === value),
  )
  const selected = options[selectedIndex]

  const measure = useCallback(() => {
    const rect = button.current?.getBoundingClientRect()
    if (!rect) return
    const below = window.innerHeight - rect.bottom - GAP * 2
    const above = rect.top - GAP * 2
    const flip = below < Math.min(LIST_MAX, 180) && above > below
    setPlace({
      left: rect.left,
      top: flip ? rect.top - GAP : rect.bottom + GAP,
      width: rect.width,
      maxHeight: Math.min(LIST_MAX, flip ? above : below),
      above: flip,
    })
  }, [])

  const show = () => {
    setActive(selectedIndex)
    measure()
    setOpen(true)
  }

  const close = (focus = true) => {
    setOpen(false)
    if (focus) button.current?.focus()
  }

  const choose = (index: number) => {
    const option = options[index]
    if (option && option.value !== value) onChange(option.value)
    close()
  }

  useLayoutEffect(() => {
    if (!open) return
    list.current?.querySelector<HTMLElement>(`[data-index="${active}"]`)?.scrollIntoView({ block: 'nearest' })
  }, [open, active])

  useEffect(() => {
    if (!open) return
    const outside = (event: PointerEvent) => {
      const target = event.target as Node
      if (!button.current?.contains(target) && !list.current?.contains(target)) close(false)
    }
    // Scrolling the page moves the button away from the list, so the list follows it.
    const reposition = (event: Event) => {
      if (list.current?.contains(event.target as Node)) return
      measure()
    }
    document.addEventListener('pointerdown', outside)
    window.addEventListener('scroll', reposition, true)
    window.addEventListener('resize', measure)
    return () => {
      document.removeEventListener('pointerdown', outside)
      window.removeEventListener('scroll', reposition, true)
      window.removeEventListener('resize', measure)
    }
  }, [open, measure])

  // Typing a few letters jumps to the first option that starts with them.
  const jumpTo = (key: string) => {
    const now = Date.now()
    typed.current = { text: (now - typed.current.at < 700 ? typed.current.text : '') + key.toLocaleLowerCase('tr'), at: now }
    const index = options.findIndex((option) => option.label.toLocaleLowerCase('tr').startsWith(typed.current.text))
    if (index >= 0) setActive(index)
    return index
  }

  const onKeyDown = (event: KeyboardEvent<HTMLButtonElement>) => {
    const last = options.length - 1
    if (!open) {
      if (['ArrowDown', 'ArrowUp', 'Enter', ' '].includes(event.key)) {
        event.preventDefault()
        show()
      }
      return
    }
    switch (event.key) {
      case 'ArrowDown':
        event.preventDefault()
        setActive((current) => Math.min(last, current + 1))
        break
      case 'ArrowUp':
        event.preventDefault()
        setActive((current) => Math.max(0, current - 1))
        break
      case 'Home':
        event.preventDefault()
        setActive(0)
        break
      case 'End':
        event.preventDefault()
        setActive(last)
        break
      case 'Enter':
      case ' ':
        event.preventDefault()
        choose(active)
        break
      case 'Escape':
        event.preventDefault()
        close()
        break
      case 'Tab':
        close(false)
        break
      default:
        if (event.key.length === 1) jumpTo(event.key)
    }
  }

  return (
    <>
      <button
        ref={button}
        type="button"
        role="combobox"
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-controls={open ? `${id}-list` : undefined}
        aria-activedescendant={open ? `${id}-${active}` : undefined}
        aria-label={label ? `${label}: ${selected?.label ?? ''}` : undefined}
        onClick={() => (open ? close() : show())}
        onKeyDown={onKeyDown}
        className={`flex w-full min-w-0 items-center justify-between gap-2 rounded-xl border px-3.5 py-2.5 text-left text-[13px] text-ink ${
          open
            ? 'border-info/50 bg-white/[0.045] ring-4 ring-info/10'
            : 'border-white/[0.07] bg-white/[0.03] hover:border-white/[0.12] hover:bg-white/[0.045]'
        } ${className}`}
      >
        <span className="truncate">{selected?.label ?? ''}</span>
        <ChevronDown
          size={15}
          aria-hidden
          className={`shrink-0 text-ink-3 transition-transform duration-200 ${open ? 'rotate-180 text-info' : ''}`}
        />
      </button>

      {open &&
        place &&
        createPortal(
          <ul
            ref={list}
            id={`${id}-list`}
            role="listbox"
            aria-label={label}
            tabIndex={-1}
            style={{
              left: place.left,
              top: place.top,
              minWidth: place.width,
              maxHeight: place.maxHeight,
              transform: place.above ? 'translateY(-100%)' : undefined,
            }}
            className="select-pop fixed z-[60] max-w-[min(22rem,calc(100vw-1rem))] overflow-auto overscroll-contain rounded-2xl bg-raised/90 p-1.5 shadow-[0_24px_60px_-20px_rgb(0_0_0/0.9)] ring-1 ring-white/10 backdrop-blur-xl [scrollbar-width:thin]"
          >
            {options.map((option, index) => {
              const isSelected = option.value === value
              return (
                <li
                  key={option.value}
                  id={`${id}-${index}`}
                  data-index={index}
                  role="option"
                  aria-selected={isSelected}
                  onPointerMove={() => setActive(index)}
                  onClick={() => choose(index)}
                  className={`flex cursor-pointer items-center justify-between gap-3 whitespace-nowrap rounded-xl px-3 py-2 text-[13px] ${
                    index === active ? 'bg-white/[0.07] text-ink' : 'text-ink-2'
                  } ${isSelected ? 'font-medium text-ivory' : ''}`}
                >
                  {option.label}
                  {isSelected && <Check size={14} className="shrink-0 text-info" aria-hidden />}
                </li>
              )
            })}
          </ul>,
          document.body,
        )}
    </>
  )
}
