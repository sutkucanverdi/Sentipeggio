import {
  ArrowUp,
  LoaderCircle,
  Radio,
  RefreshCw,
} from 'lucide-react'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  Button,
  ErrorNote,
  ImpactBadge,
  NewsDirectionBadge,
  PageHeader,
  Panel,
  Skeleton,
  Toggle,
} from '../components/ui'
import { api, type NewsItem, type NewsSource } from '../lib/api'
import { relativeTime } from '../lib/format'
import { useNow, useResource } from '../lib/hooks'
import {
  IMPACTFUL,
  NEWS_COINS,
  SOURCE_KIND,
  matchesFilter,
  mergeNews,
  newsTime,
  safeUrl,
  sourceHealth,
  sourceProblem,
  type NewsFilter,
} from '../lib/news'
import { openEventStream, type StreamStatus } from '../lib/sse'
import { Select } from '../components/Select'

const PAGE = 50
const FRESH_MS = 8000
/** Further down than this, new articles wait behind a "new items" pill instead of moving the list. */
const SCROLL_HOLD = 280

function StreamBadge({ status }: { status: StreamStatus }) {
  const live = status === 'live'
  const text = live ? 'Canlı' : status === 'stopped' ? 'Bağlantı kapalı' : 'Bağlanıyor'
  return (
    <span
      role="status"
      className={`inline-flex items-center gap-1.5 text-xs font-semibold ${live ? 'text-up' : 'text-ink-3'}`}
    >
      {live ? (
        <Radio size={13} aria-hidden />
      ) : (
        <LoaderCircle size={13} className={status === 'stopped' ? '' : 'animate-spin'} aria-hidden />
      )}
      {text}
    </span>
  )
}

function NewsRow({ item, fresh, now }: { item: NewsItem; fresh: boolean; now: number }) {
  const link = safeUrl(item.url)
  const coins = item.main_coin
    ? [item.main_coin, ...item.coins.filter((coin) => coin !== item.main_coin)]
    : item.coins
  return (
    <article className={`px-4 py-3.5 ${fresh ? 'arrive' : ''}`}>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[12px] text-ink-3">
        <span className="num" title={newsTime(item)}>
          {relativeTime(newsTime(item), now)}
        </span>
        <span className="min-w-0 truncate">{item.source}</span>
        {coins.length > 0 && (
          <span aria-label="İlgili coinler">
            {coins.map((coin, index) => (
              <span key={coin} className={coin === item.main_coin ? 'font-semibold text-ink' : ''}>
                {index > 0 && ' '}
                {coin}
              </span>
            ))}
          </span>
        )}
        <span className="ml-auto flex items-center gap-3">
          <ImpactBadge impact={item.analyzed ? item.impact : null} />
          {item.analyzed && <NewsDirectionBadge direction={item.direction} />}
        </span>
      </div>
      <h3 className="mt-1 text-[15px] font-semibold leading-snug text-ink wrap-anywhere">
        {link ? (
          <a href={link} target="_blank" rel="noopener noreferrer" className="hover:text-info hover:underline">
            {item.title}
            <span className="sr-only"> (yeni sekmede açılır)</span>
          </a>
        ) : (
          item.title
        )}
      </h3>
      {item.analyzed && !item.read_by_ai ? (
        <>
          {item.summary && (
            <p className="mt-1 line-clamp-2 max-w-3xl text-[13.5px] leading-relaxed text-ink-2 wrap-anywhere">{item.summary}</p>
          )}
          <p className="mt-1 text-[12px] text-ink-3">
            Yapay zekâya ulaşılamadı; puan basit kelime kurallarından. Bot bu puanla işlem açmaz.
          </p>
        </>
      ) : item.analyzed && item.summary_tr ? (
        <p className="mt-1 max-w-3xl text-[13.5px] leading-relaxed text-ink-2 wrap-anywhere">{item.summary_tr}</p>
      ) : (
        <>
          {item.summary && (
            <p className="mt-1 line-clamp-2 max-w-3xl text-[13.5px] leading-relaxed text-ink-2 wrap-anywhere">{item.summary}</p>
          )}
          <p className="mt-1 text-[12px] text-ink-3">Yapay zekâ henüz okumadı; Türkçe özet birazdan gelir.</p>
        </>
      )}
    </article>
  )
}

function NewsSkeleton() {
  return (
    <div className="px-4 py-3.5">
      <div className="flex gap-2">
        <Skeleton className="h-3 w-24" />
        <Skeleton className="h-3 w-14" />
        <Skeleton className="ml-auto h-4 w-24" />
      </div>
      <Skeleton className="mt-3 h-4 w-11/12" />
      <Skeleton className="mt-2 h-3 w-full" />
      <Skeleton className="mt-1.5 h-3 w-2/3" />
    </div>
  )
}

const healthDot = { ok: 'bg-up', error: 'bg-down', off: 'bg-ink-3', waiting: 'bg-warn' } as const
const healthText = { ok: 'text-up', error: 'text-down', off: 'text-ink-3', waiting: 'text-warn' } as const

function SourcesPanel({ now }: { now: number }) {
  const sources = useResource(api.newsSources)
  const reload = sources.reload
  useEffect(() => {
    const timer = window.setInterval(() => void reload(), 60000)
    return () => window.clearInterval(timer)
  }, [reload])

  const list = sources.data ?? []
  const working = list.filter((source) => sourceHealth(source).state === 'ok').length

  return (
    <Panel
      title="Haber kaynakları"
      aside={
        <button
          type="button"
          aria-label="Kaynakları yenile"
          onClick={() => void reload()}
          className="text-ink-3 hover:text-ink"
        >
          <RefreshCw size={14} aria-hidden />
        </button>
      }
    >
      {sources.loading && !sources.data && (
        <div className="space-y-3">
          {[0, 1, 2].map((key) => (
            <Skeleton key={key} className="h-9 w-full" />
          ))}
        </div>
      )}
      <ErrorNote message={sources.error} />
      {sources.data && (
        <>
          <p className="mb-3 text-xs text-ink-2">
            <span className="num font-semibold text-ink">
              {working}/{list.length}
            </span>{' '}
            kaynak şu an çalışıyor.
          </p>
          {list.length === 0 && (
            <p className="text-xs text-ink-3">Sunucuda tanımlı haber kaynağı yok.</p>
          )}
          <ul className="divide-y divide-line">
            {list.map((source: NewsSource) => {
              const health = sourceHealth(source)
              return (
                <li key={source.name} className="py-2.5">
                  <div className="flex items-center gap-2">
                    <span className={`size-2 shrink-0 rounded-[1px] ${healthDot[health.state]}`} aria-hidden />
                    <span className="min-w-0 flex-1 truncate text-[13px] font-semibold" title={source.name}>
                      {source.name}
                    </span>
                    <span className={`shrink-0 text-xs font-semibold ${healthText[health.state]}`}>
                      {health.text}
                    </span>
                  </div>
                  <div className="mt-0.5 flex flex-wrap gap-x-3 pl-4 text-[11px] text-ink-3">
                    <span>{SOURCE_KIND[source.kind] ?? source.kind}</span>
                    <span className="num">24 saatte {source.items_24h} haber</span>
                    {source.last_ok_at && <span>son başarılı: {relativeTime(source.last_ok_at, now)}</span>}
                  </div>
                  {source.last_error && (
                    <p className="mt-0.5 pl-4 text-[12px] text-ink-2 wrap-anywhere">{sourceProblem(source.last_error)}</p>
                  )}
                </li>
              )
            })}
          </ul>
        </>
      )}
    </Panel>
  )
}

function HowToRead() {
  return (
    <Panel title="Nasıl okunur?">
      <dl className="space-y-2.5 text-xs text-ink-2">
        <div>
          <dt className="font-semibold text-ink">Etki puanı (0–100)</dt>
          <dd>
            Haberin fiyatı ne kadar oynatabileceğine dair yapay zekâ tahmini. 0–39 Düşük, 40–69 Orta, 70+
            Yüksek.
          </dd>
        </div>
        <div>
          <dt className="font-semibold text-ink">Yön</dt>
          <dd>Yükseliş: fiyat için olumlu. Düşüş: olumsuz. Nötr: belirgin bir etki beklenmiyor.</dd>
        </div>
        <div>
          <dt className="font-semibold text-ink">Otomatik Pilot</dt>
          <dd>Açıksa, belirlediğiniz etki puanının üzerindeki haberlerde işlem düşünür.</dd>
        </div>
      </dl>
    </Panel>
  )
}

export function NewsPage() {
  const now = useNow(30000)
  const [coin, setCoin] = useState<string | null>(null)
  const [impactfulOnly, setImpactfulOnly] = useState(false)
  const [source, setSource] = useState<string | null>(null)
  const [items, setItems] = useState<NewsItem[]>([])
  const [pending, setPending] = useState<NewsItem[]>([])
  const [fresh, setFresh] = useState<ReadonlySet<string>>(new Set())
  const [loading, setLoading] = useState(true)
  const [loadingMore, setLoadingMore] = useState(false)
  const [hasMore, setHasMore] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [status, setStatus] = useState<StreamStatus>('connecting')

  const filter: NewsFilter = useMemo(() => ({ coin, impactfulOnly, source }), [coin, impactfulOnly, source])
  const serverFilter = useRef(filter)
  serverFilter.current = filter
  const known = useRef(new Set<string>())
  known.current = new Set(items.map((item) => item.id))

  const markFresh = useCallback((ids: string[]) => {
    if (!ids.length) return
    setFresh((current) => new Set([...current, ...ids]))
    window.setTimeout(() => {
      setFresh((current) => {
        const next = new Set(current)
        for (const id of ids) next.delete(id)
        return next
      })
    }, FRESH_MS)
  }, [])

  // The list itself: coin and impact filter on the server, source in the browser.
  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(null)
    setPending([])
    api
      .news({ coin: coin ?? undefined, limit: PAGE, min_impact: impactfulOnly ? IMPACTFUL : undefined })
      .then((rows) => {
        if (cancelled) return
        setItems(mergeNews([], rows))
        setHasMore(rows.length >= PAGE)
      })
      .catch((cause: Error) => {
        if (!cancelled) setError(cause.message)
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [coin, impactfulOnly])

  // Live stream: updates to listed articles land in place, new ones are prepended.
  useEffect(() => {
    const abort = new AbortController()
    void openEventStream({
      path: '/news/stream',
      abort: abort.signal,
      onStatus: setStatus,
      onEvent: (event) => {
        if (event.event !== 'news') return
        let item: NewsItem
        try {
          item = JSON.parse(event.data) as NewsItem
        } catch {
          return
        }
        if (!item?.id) return
        const { coin: coinNow, impactfulOnly: impactNow } = serverFilter.current
        const listed = known.current.has(item.id)
        if (!listed && !matchesFilter(item, { coin: coinNow, impactfulOnly: impactNow, source: null })) return
        if (listed) {
          setItems((current) => mergeNews(current, [item]))
          setPending((current) => current.map((row) => (row.id === item.id ? item : row)))
          return
        }
        if (window.scrollY > SCROLL_HOLD) {
          setPending((current) => mergeNews(current, [item]))
        } else {
          setItems((current) => mergeNews(current, [item]))
          markFresh([item.id])
        }
      },
    })
    return () => abort.abort()
  }, [markFresh])

  const showPending = () => {
    const ids = pending.map((item) => item.id)
    setItems((current) => mergeNews(current, pending))
    setPending([])
    markFresh(ids)
    window.scrollTo({ top: 0, behavior: 'smooth' })
  }

  const loadMore = async () => {
    const oldest = items[items.length - 1]
    if (!oldest) return
    setLoadingMore(true)
    try {
      const rows = await api.news({
        coin: coin ?? undefined,
        limit: PAGE,
        min_impact: impactfulOnly ? IMPACTFUL : undefined,
        before: newsTime(oldest),
      })
      setItems((current) => mergeNews(current, rows))
      setHasMore(rows.length >= PAGE)
    } catch (cause) {
      setError((cause as Error).message)
    } finally {
      setLoadingMore(false)
    }
  }

  const visible = items.filter((item) => matchesFilter(item, filter))
  const sourceNames = useMemo(
    () => [...new Set(items.map((item) => item.source))].sort((a, b) => a.localeCompare(b, 'tr')),
    [items],
  )
  const pendingVisible = pending.filter((item) => matchesFilter(item, filter)).length

  const chip = (active: boolean) =>
    `shrink-0 rounded-md border px-2 py-0.5 text-[12px] font-medium ${
      active ? 'border-info bg-info/12 text-ink' : 'border-line text-ink-2 hover:border-ink-3/60 hover:text-ink'
    }`

  return (
    <>
      <PageHeader
        title="Canlı Haberler"
        description="Kripto dünyasından haberler geldikçe burada. Yapay zekâ her haberi okur, Türkçe özetler ve fiyata etkisini puanlar; yorumları yanılabilir ve yatırım tavsiyesi değildir."
      />
      <div className="grid grid-cols-1 items-start gap-4 xl:grid-cols-[minmax(0,1fr)_320px]">
        <div className="min-w-0 space-y-3">
          <div className="surface space-y-3 p-3">
            <div className="flex flex-wrap gap-1.5" role="group" aria-label="Coin filtresi">
              <button type="button" aria-pressed={coin === null} onClick={() => setCoin(null)} className={chip(coin === null)}>
                Tümü
              </button>
              {NEWS_COINS.map((symbol) => (
                <button
                  key={symbol}
                  type="button"
                  aria-pressed={coin === symbol}
                  onClick={() => setCoin(coin === symbol ? null : symbol)}
                  className={chip(coin === symbol)}
                >
                  {symbol}
                </button>
              ))}
            </div>
            <div className="flex flex-wrap items-center gap-x-4 gap-y-2 border-t border-line pt-3">
              <label className="flex items-center gap-2 text-[13px]">
                <Toggle
                  label="Yalnızca etkili haberler"
                  checked={impactfulOnly}
                  onChange={setImpactfulOnly}
                />
                <span>
                  Yalnızca etkili haberler <span className="text-xs text-ink-3">(puan {IMPACTFUL}+)</span>
                </span>
              </label>
              <label className="flex min-w-0 items-center gap-2 text-[13px]">
                <span className="shrink-0 text-ink-2">Kaynak</span>
                <span className="w-48 min-w-0">
                  <Select
                    label="Haber kaynağı"
                    value={source ?? ''}
                    onChange={(name) => setSource(name || null)}
                    options={[{ value: '', label: 'Tümü' }, ...sourceNames.map((name) => ({ value: name, label: name }))]}
                  />
                </span>
              </label>
              <span className="ml-auto">
                <StreamBadge status={status} />
              </span>
            </div>
          </div>

          {pendingVisible > 0 && (
            <div className="sticky top-14 z-10 flex justify-center">
              <button
                type="button"
                onClick={showPending}
                className="inline-flex items-center gap-1.5 rounded-md bg-info px-3 py-1.5 text-[12px] font-semibold text-[color:var(--color-base)] hover:bg-info/85"
              >
                <ArrowUp size={13} aria-hidden />
                {pendingVisible} yeni haber
              </button>
            </div>
          )}

          <ErrorNote message={error} />
          {loading && (
            <div className="surface divide-y divide-line" aria-busy="true" aria-label="Haberler yükleniyor">
              {[0, 1, 2, 3].map((key) => (
                <NewsSkeleton key={key} />
              ))}
            </div>
          )}
          {!loading && !error && visible.length === 0 && (
            <div className="surface px-4 py-6">
              <p className="text-[13px] font-semibold">
                {items.length ? 'Bu filtrede haber yok' : 'Henüz haber gelmedi'}
              </p>
              <p className="mt-0.5 text-[13px] text-ink-2">
                {items.length
                  ? 'Filtreleri gevşetin ya da yeni haberlerin gelmesini bekleyin.'
                  : 'Kaynaklar düzenli olarak taranıyor; yeni haber gelince burada kendiliğinden görünür.'}
              </p>
            </div>
          )}
          {!loading && visible.length > 0 && (
            <div className="surface divide-y divide-line">
              {visible.map((item) => (
                <NewsRow key={item.id} item={item} fresh={fresh.has(item.id)} now={now} />
              ))}
            </div>
          )}
          {!loading && hasMore && items.length > 0 && (
            <div className="flex justify-center pt-1">
              <Button busy={loadingMore} onClick={() => void loadMore()}>
                Daha eski haberleri yükle
              </Button>
            </div>
          )}
        </div>

        <aside className="min-w-0 space-y-4">
          <SourcesPanel now={now} />
          <HowToRead />
        </aside>
      </div>
    </>
  )
}
