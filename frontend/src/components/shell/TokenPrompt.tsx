// Asks for the server's API token when the API answers 401: a server started with
// GLOWFIN_API_TOKEN (for example one shared on a network) only answers browsers that send it.
// The token goes to the server in a request body and comes back as an HttpOnly cookie, so the
// page never stores it.

import { useEffect, useId, useState } from "react";
import type { FormEvent } from "react";
import { KeyRound, Loader2 } from "lucide-react";

import { ApiError, signIn, TOKEN_REQUIRED_EVENT } from "../../lib/api";
import { Dialog } from "../ui/Dialog";

export function TokenPrompt() {
  const [open, setOpen] = useState(false);
  const [token, setToken] = useState("");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const id = useId();

  useEffect(() => {
    const show = () => setOpen(true);
    window.addEventListener(TOKEN_REQUIRED_EVENT, show);
    return () => window.removeEventListener(TOKEN_REQUIRED_EVENT, show);
  }, []);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!token.trim() || pending) return;
    setPending(true);
    setError(null);
    try {
      await signIn(token.trim());
      // Everything that failed without the token loads again with it.
      window.location.reload();
    } catch (err) {
      setPending(false);
      setError(
        err instanceof ApiError && err.status === 401
          ? "That isn't this server's token. Check GLOWFIN_API_TOKEN where the server runs."
          : err instanceof Error
            ? err.message
            : "Couldn't reach the server.",
      );
    }
  };

  return (
    <Dialog
      open={open}
      onClose={() => setOpen(false)}
      title="This server needs its access token"
      description={
        <>
          It was started with{" "}
          <code className="font-mono">GLOWFIN_API_TOKEN</code>. Paste that token
          to use Glowfin in this browser; it&apos;s kept in a cookie only this
          server can read.
        </>
      }
    >
      <form onSubmit={submit} className="flex flex-col gap-4">
        <div>
          <label htmlFor={`${id}-token`} className="field-label">
            Access token
          </label>
          <div className="relative">
            <KeyRound
              size={15}
              className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-text-secondary"
              aria-hidden="true"
            />
            <input
              id={`${id}-token`}
              type="password"
              autoComplete="current-password"
              value={token}
              onChange={(e) => setToken(e.target.value)}
              className="field w-full pl-9 font-mono"
              aria-describedby={error ? `${id}-error` : undefined}
            />
          </div>
        </div>
        {error && (
          <p
            id={`${id}-error`}
            role="alert"
            className="rounded-xl border border-danger/30 bg-danger/5 px-3 py-2 text-sm"
          >
            {error}
          </p>
        )}
        <div className="flex items-center gap-3">
          <button
            type="submit"
            disabled={pending || !token.trim()}
            className="btn-primary"
          >
            {pending && <Loader2 size={15} className="animate-spin" />}
            Continue
          </button>
        </div>
      </form>
    </Dialog>
  );
}
