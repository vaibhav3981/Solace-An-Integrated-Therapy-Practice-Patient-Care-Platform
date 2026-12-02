import { Component } from "react";

export default class AppErrorBoundary extends Component {
  state = { error: null };

  static getDerivedStateFromError(error) {
    return { error };
  }

  componentDidCatch(error, info) {
    if (import.meta.env.DEV) {
      console.error("Authenticated page render failed", error, info);
    }
  }

  retry = () => this.setState({ error: null });

  render() {
    if (!this.state.error) return this.props.children;
    return (
      <section className="content error-boundary" role="alert">
        <div className="card empty-state">
          <h2>Something went wrong</h2>
          <img className="empty-mascot" src="/assets/solace/mascots/mascot-calm.svg" alt="" aria-hidden="true" />
          <p>Solace could not display this page. No clinical details have been shown or changed.</p>
          <div className="button-row">
            <button className="btn btn-primary" type="button" onClick={this.retry}>Try again</button>
            <button className="btn btn-ghost" type="button" onClick={() => window.location.reload()}>Reload page</button>
          </div>
        </div>
      </section>
    );
  }
}
