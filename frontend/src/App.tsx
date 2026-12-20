import { useState } from 'react'
import { AppShell } from './components/AppShell'
import { ErrorBoundary } from './components/ErrorBoundary'
import { useRouter } from './hooks/useRouter'
import { useWatchlist } from './hooks/useWatchlist'
import { AccountPage } from './pages/AccountPage'
import { DiscoverPage } from './pages/DiscoverPage'
import { EquityProfilePage } from './pages/EquityProfilePage'
import { LegalPage } from './pages/LegalPage'
import { MarketsPage } from './pages/MarketsPage'
import { PortfolioPage } from './pages/PortfolioPage'
import { PricingPage } from './pages/PricingPage'
import { QuantLabPage } from './pages/QuantLabPage'
import { ResearchPage } from './pages/ResearchPage'
import { WatchlistPage } from './pages/WatchlistPage'
import { ThemeProvider } from './theme/ThemeProvider'

function FinQuantApp() {
  const { route, navigate } = useRouter()
  const watchlist = useWatchlist()
  const [devNotice, setDevNotice] = useState<string | null>(null)

  const renderPage = () => {
    switch (route.page) {
      case 'markets':
        return (
          <MarketsPage
            navigate={navigate}
            watchlistHas={watchlist.has}
            watchlistToggle={watchlist.toggle}
            onNoticeChange={setDevNotice}
          />
        )
      case 'discover':
        return <DiscoverPage navigate={navigate} />
      case 'equity':
        return (
          <EquityProfilePage
            ticker={route.ticker}
            navigate={navigate}
            watchlistHas={watchlist.has}
            watchlistToggle={watchlist.toggle}
          />
        )
      case 'watchlist':
        return (
          <WatchlistPage
            symbols={watchlist.symbols}
            add={watchlist.add}
            remove={watchlist.remove}
            move={watchlist.move}
            navigate={navigate}
          />
        )
      case 'research':
        return <ResearchPage defaultTicker={route.ticker} />
      case 'portfolio':
        return <PortfolioPage />
      case 'quant':
        return <QuantLabPage defaultTicker={route.ticker} />
      case 'pricing':
        return <PricingPage />
      case 'account':
        return <AccountPage navigate={navigate} />
      case 'legal':
        return <LegalPage doc={route.doc} />
    }
  }

  return (
    <AppShell
      route={route}
      navigate={navigate}
      watchlistCount={watchlist.symbols.length}
      devDataNotice={devNotice}
    >
      <ErrorBoundary>{renderPage()}</ErrorBoundary>
    </AppShell>
  )
}

export default function App() {
  return (
    <ThemeProvider>
      <FinQuantApp />
    </ThemeProvider>
  )
}
