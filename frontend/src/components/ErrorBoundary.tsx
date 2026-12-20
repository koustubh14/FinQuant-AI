import { Component } from 'react'
import type { ErrorInfo, ReactNode } from 'react'

interface Props {
  children: ReactNode
}

interface State {
  hasError: boolean
  message: string
}

export class ErrorBoundary extends Component<Props, State> {
  state: State = { hasError: false, message: '' }

  static getDerivedStateFromError(error: Error): State {
    return { hasError: true, message: error.message || 'Unexpected rendering error.' }
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error('FinQuant UI error:', error, info.componentStack)
  }

  render() {
    if (this.state.hasError) {
      return (
        <section className="card error-box" role="alert" style={{ margin: '2rem auto', maxWidth: 640 }}>
          <h2>Something went wrong</h2>
          <p className="muted small">{this.state.message}</p>
          <button
            type="button"
            className="btn btn-primary"
            onClick={() => this.setState({ hasError: false, message: '' })}
          >
            Try again
          </button>
        </section>
      )
    }
    return this.props.children
  }
}
