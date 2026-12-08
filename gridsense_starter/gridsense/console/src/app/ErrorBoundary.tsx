import { Component, type ErrorInfo, type ReactNode } from "react";

type Props = {
  children: ReactNode;
};

type State = {
  error: Error | null;
};

export default class ErrorBoundary extends Component<Props, State> {
  state: State = { error: null };

  static getDerivedStateFromError(error: Error): State {
    return { error };
  }

  componentDidCatch(_error: Error, _info: ErrorInfo): void {
    // Render fallback UI cleanly without leaking stack traces to operators.
  }

  private handleReset = (): void => {
    this.setState({ error: null });
  };

  render(): ReactNode {
    if (this.state.error) {
      return (
        <main className="platform-boundary" role="alert">
          <div className="platform-boundary-card">
            <span className="operations-eyebrow">Console recovery</span>
            <h1>Something went wrong in this panel</h1>
            <p>{this.state.error.message || "An unexpected rendering error occurred."}</p>
            <button type="button" className="platform-button" onClick={this.handleReset}>
              Reload panel
            </button>
          </div>
        </main>
      );
    }
    return this.props.children;
  }
}
