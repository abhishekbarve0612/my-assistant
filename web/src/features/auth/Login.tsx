import { useId, useState, type FormEvent } from "react";
import { ApiError, login } from "../../api/client";
import { Button } from "../../ui/Button";
import { BrandMark } from "../../ui/Icon";

/** Shown only when the app is bound off loopback and the browser has no session. */
export function Login({ onSignedIn }: { onSignedIn: () => void }) {
  const [passphrase, setPassphrase] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const errorId = useId();

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!passphrase || busy) return;
    setBusy(true); setError(null);
    try {
      await login(passphrase);
      onSignedIn();
    } catch (failure) {
      setError(failure instanceof ApiError ? failure.message : "Couldn't sign in. Check that the assistant is running.");
      setBusy(false);
    }
  };

  return <main className="boot">
    <form className="boot-card login" onSubmit={submit} noValidate>
      <BrandMark />
      <h1>Sign in</h1>
      <p>This assistant is reachable from other devices, so it needs your passphrase.</p>
      <div className="field">
        <label htmlFor={`${errorId}-field`}>Passphrase</label>
        <input id={`${errorId}-field`} type="password" autoComplete="current-password" autoFocus value={passphrase}
          onChange={(event) => setPassphrase(event.target.value)} aria-invalid={error ? true : undefined}
          aria-describedby={error ? errorId : undefined} />
      </div>
      {error && <p id={errorId} className="field-error" role="alert">{error}</p>}
      <Button type="submit" variant="primary" busy={busy} disabled={!passphrase}>Sign in</Button>
    </form>
  </main>;
}
