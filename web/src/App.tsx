import { useEffect, useState } from "react";

interface Health {
  ok: boolean;
  provider_mode: string;
}

/** Placeholder shell until the product UI arrives (plan Task 18). */
export default function App() {
  const [health, setHealth] = useState<Health | null>(null);
  const [error, setError] = useState(false);

  useEffect(() => {
    fetch("/api/v1/health")
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(String(r.status)))))
      .then(setHealth)
      .catch(() => setError(true));
  }, []);

  return (
    <main>
      <h1>Assistant</h1>
      {health && <p>Running in {health.provider_mode} mode.</p>}
      {error && <p>The assistant server isn't reachable. Start it with `python -m assistant run`.</p>}
    </main>
  );
}
