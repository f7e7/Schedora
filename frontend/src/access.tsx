import { useState } from "react";
import { useForm } from "react-hook-form";
import { useQuery } from "@tanstack/react-query";
import { z } from "zod";
import { Button } from "@/components/ui/button";

const authPath = "/api/v1/auth";
const sessionSchema = z.object({
  tenants: z.array(z.string()),
  platform_admin: z.boolean(),
  csrf_token: z.string(),
});
const optionSchema = z.object({ oidc: z.boolean(), mfa: z.boolean() });
const messages: Record<string, string> = {
  invalid_credentials: "Check your email, password, and authenticator code.",
  invalid_or_expired_token: "This code is invalid or expired.",
  password_required: "Choose a password to activate your new account.",
  rate_limit_exceeded: "Too many attempts. Try again in a minute.",
  identity_protection_unavailable: "Account protection is temporarily unavailable.",
  invalid_mfa_code: "Enter a current authenticator code.",
  mfa_required: "Enter the code from your authenticator app.",
  mfa_not_enabled: "No authenticator is configured for this account.",
  mfa_already_enabled: "An authenticator is already active.",
  session_required: "Your session has ended. Sign in again.",
};

type Mode = "login" | "activate" | "recovery" | "reset" | "sso" | "enroll" | "confirm" | "disable";
type Fields = { email?: string; password?: string; code?: string; token?: string };

const labels: Record<Mode, string> = {
  login: "Sign in",
  activate: "Accept invitation",
  recovery: "Request reset code",
  reset: "Set new password",
  sso: "Verify authenticator",
  enroll: "Set up authenticator",
  confirm: "Activate authenticator",
  disable: "Remove authenticator",
};

const routes: Record<Mode, string> = {
  login: "/login",
  activate: "/invitation/accept",
  recovery: "/password/recovery",
  reset: "/password/reset",
  sso: "/oidc/mfa",
  enroll: "/mfa/enrollment",
  confirm: "/mfa/confirm",
  disable: "/mfa/disable",
};

async function accountRequest(path: string, init?: RequestInit): Promise<unknown> {
  const response = await fetch(authPath + path, init);
  if (!response.ok) {
    const problem = z.object({ code: z.string() }).safeParse(await response.json());
    const message = problem.success ? messages[problem.data.code] : undefined;
    throw new Error(message ?? "The account request could not be completed.");
  }
  return response.status === 204 ? undefined : response.json();
}

const inputStyle = "mt-1 block w-full rounded-md border border-border px-3 py-2";

export function Access() {
  const [mode, setMode] = useState<Mode>(
    new URLSearchParams(window.location.search).get("sso") === "mfa" ? "sso" : "login",
  );
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [setupKey, setSetupKey] = useState("");
  const form = useForm<Fields>({ shouldUnregister: true });
  const session = useQuery({
    queryKey: ["identity", "session"],
    queryFn: async () => {
      const response = await fetch(authPath + "/session");
      if (response.status === 401) return null;
      if (!response.ok) throw new Error("Unable to check your session.");
      return sessionSchema.parse(await response.json());
    },
    retry: false,
  });
  const options = useQuery({
    queryKey: ["identity", "options"],
    queryFn: async () => optionSchema.parse(await accountRequest("/options")),
    retry: false,
  });

  function select(next: Mode) {
    form.reset();
    setError("");
    setNotice("");
    setSetupKey("");
    setMode(next);
  }

  async function submit(fields: Fields) {
    setError("");
    setNotice("");
    const body = Object.fromEntries(Object.entries(fields).filter(([, value]) => value !== ""));
    const headers: Record<string, string> = { "Content-Type": "application/json" };
    if (session.data) headers["X-CSRF-Token"] = session.data.csrf_token;
    try {
      const result = await accountRequest(routes[mode], {
        method: "POST",
        headers,
        body: JSON.stringify(body),
      });
      if (mode === "enroll") {
        const payload = z.object({ provisioning_uri: z.string() }).parse(result);
        const key = new URL(payload.provisioning_uri).searchParams.get("secret");
        if (!key) throw new Error("Unable to read the authenticator setup key.");
        select("confirm");
        setSetupKey(key);
      } else if (mode === "recovery") {
        select("reset");
        setNotice("If the account exists, a reset code will be sent to that address.");
      } else {
        const message =
          mode === "activate"
            ? "Invitation accepted. You can sign in."
            : mode === "reset"
              ? "Password updated. Sign in with your new password."
              : mode === "confirm"
                ? "Authenticator active."
                : mode === "disable"
                  ? "Authenticator removed."
                  : "";
        select("login");
        window.history.replaceState(null, "", "/access");
        setNotice(message);
        await session.refetch();
      }
    } catch (reason) {
      setError(
        reason instanceof Error ? reason.message : "The account request could not be completed.",
      );
    }
  }

  async function signOut() {
    if (!session.data) return;
    try {
      await accountRequest("/logout", {
        method: "POST",
        headers: { "X-CSRF-Token": session.data.csrf_token },
      });
      select("login");
      await session.refetch();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Sign-out failed.");
    }
  }

  const showEmail = mode === "login" || mode === "recovery";
  const showPassword = ["login", "activate", "reset", "enroll", "disable"].includes(mode);
  const showCode = ["login", "sso", "confirm", "disable"].includes(mode);
  const showToken = mode === "activate" || mode === "reset";
  const changingFactor = ["enroll", "confirm", "disable"].includes(mode);
  const showForm = !session.isPending && (session.data ? changingFactor : !changingFactor);

  return (
    <main className="mx-auto max-w-lg px-6 py-14">
      <a href="/" className="text-sm font-semibold text-primary">
        Schedora
      </a>
      <section className="mt-5 grid gap-5 rounded-xl border border-border bg-white p-6 sm:p-8">
        <h1 className="text-2xl font-semibold">{showForm ? labels[mode] : "Account access"}</h1>
        {session.isPending && <p role="status">Checking your session…</p>}
        {session.isError && <p role="alert">Unable to check your session.</p>}
        {notice && <p role="status">{notice}</p>}
        {error && (
          <p role="alert" className="text-red-800">
            {error}
          </p>
        )}
        {session.data && (
          <>
            <p>
              Signed in. {session.data.platform_admin && "Platform administrator. "}
              {session.data.tenants.length} university memberships.
            </p>
            <div className="flex flex-wrap gap-2">
              <Button variant="outline" type="button" onClick={() => void signOut()}>
                Sign out
              </Button>
              {options.data?.mfa && !changingFactor && (
                <>
                  <Button variant="outline" type="button" onClick={() => select("enroll")}>
                    Set up authenticator
                  </Button>
                  <Button variant="outline" type="button" onClick={() => select("disable")}>
                    Remove authenticator
                  </Button>
                </>
              )}
            </div>
          </>
        )}
        {showForm && (
          <form className="grid gap-4" onSubmit={(event) => void form.handleSubmit(submit)(event)}>
            {showEmail && (
              <label>
                Email
                <input
                  className={inputStyle}
                  type="email"
                  autoComplete="email"
                  required
                  {...form.register("email")}
                />
              </label>
            )}
            {showToken && (
              <label>
                {mode === "activate" ? "Invitation code" : "Reset code"}
                <input
                  className={inputStyle}
                  autoComplete="off"
                  required
                  maxLength={100}
                  {...form.register("token")}
                />
              </label>
            )}
            {showPassword && (
              <label>
                {mode === "activate" ? "Password for a new account" : "Password"}
                <input
                  className={inputStyle}
                  type="password"
                  maxLength={1024}
                  minLength={mode === "reset" || mode === "activate" ? 12 : undefined}
                  required={mode !== "activate"}
                  autoComplete={showToken ? "new-password" : "current-password"}
                  {...form.register("password")}
                />
              </label>
            )}
            {setupKey && (
              <p>
                Enter this key in your authenticator app as a time-based account.
                <code className="mt-2 block break-all rounded bg-muted p-2">{setupKey}</code>
              </p>
            )}
            {showCode && (
              <label>
                Authenticator code{mode === "login" && " (if enabled)"}
                <input
                  className={inputStyle}
                  inputMode="numeric"
                  autoComplete="one-time-code"
                  pattern="[0-9]{6}"
                  maxLength={6}
                  required={mode !== "login"}
                  {...form.register("code")}
                />
              </label>
            )}
            <Button
              type="submit"
              className="justify-self-start"
              disabled={form.formState.isSubmitting}
            >
              {labels[mode]}
            </Button>
          </form>
        )}
        {session.data === null && mode !== "sso" && (
          <div className="flex flex-wrap gap-2">
            {mode !== "login" && (
              <Button variant="outline" onClick={() => select("login")}>
                Sign in
              </Button>
            )}
            {mode === "login" && options.data?.oidc && (
              <Button variant="outline" asChild>
                <a href={authPath + "/oidc/start"}>Use single sign-on</a>
              </Button>
            )}
            {mode === "login" && (
              <>
                <Button variant="outline" onClick={() => select("activate")}>
                  Accept invitation
                </Button>
                <Button variant="outline" onClick={() => select("recovery")}>
                  Forgot password
                </Button>
              </>
            )}
          </div>
        )}
        {mode === "sso" && (
          <a className="text-primary" href="/access">
            Back to sign-in
          </a>
        )}
        {changingFactor && (
          <Button variant="outline" onClick={() => select("login")}>
            Cancel
          </Button>
        )}
      </section>
    </main>
  );
}
