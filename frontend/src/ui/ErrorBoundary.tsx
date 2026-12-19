import { Component, type ReactNode } from 'react'

// Catches a failed lazy chunk (e.g. the 3D preview) and shows the given fallback instead of a blank area.
export class ErrorBoundary extends Component<{ fallback: ReactNode; children: ReactNode }, { failed: boolean }> {
  state = { failed: false }
  static getDerivedStateFromError() { return { failed: true } }
  render() { return this.state.failed ? this.props.fallback : this.props.children }
}
