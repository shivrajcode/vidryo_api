import { useEffect } from "react";
import { Link } from "react-router";

export default function NotFound() {
  useEffect(() => {
    document.title = "Page not found · Vidyro";
  }, []);
  return (
    <div className="center-page">
      <div className="empty">
        <span className="big-code">404</span>
        <strong>This page doesn’t exist</strong>
        <p className="muted">The link may be old, or the page has moved.</p>
        <div className="row-gap">
          <Link className="btn" to="/">Go home</Link>
          <Link className="btn btn-secondary" to="/app">Open dashboard</Link>
        </div>
      </div>
    </div>
  );
}
