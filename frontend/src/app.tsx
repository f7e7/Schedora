import { zodResolver } from "@hookform/resolvers/zod";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { Access } from "@/access";
import { Button } from "@/components/ui/button";
import { fetchReadiness, refreshSettings } from "@/lib/health";

const services = [
  ["postgres", "PostgreSQL"],
  ["redis", "Redis"],
] as const;

export function App() {
  return window.location.pathname === "/access" ? <Access /> : <ServiceStatus />;
}

function ServiceStatus() {
  const [seconds, setSeconds] = useState(15);
  const form = useForm({ resolver: zodResolver(refreshSettings), defaultValues: { seconds } });
  const health = useQuery({
    queryKey: ["service", "readiness"],
    queryFn: ({ signal }) => fetchReadiness(signal),
    refetchInterval: seconds * 1000,
    retry: false,
  });
  const report = health.isError ? undefined : health.data;
  const message = health.isPending
    ? "Checking services…"
    : report?.status === "ready"
      ? "Services ready"
      : report?.status === "degraded"
        ? "A dependency is unavailable"
        : "Unable to reach the readiness endpoint";

  return (
    <>
      <header className="border-b border-border bg-white">
        <div className="mx-auto flex max-w-5xl items-center justify-between gap-4 px-6 py-5">
          <div className="flex items-center gap-3">
            <span className="grid gap-1 rounded-lg bg-primary p-2" aria-hidden="true">
              <span className="h-1 w-4 rounded-full bg-white" />
              <span className="h-1 w-3 rounded-full bg-white/80" />
              <span className="h-1 w-2 rounded-full bg-white/60" />
            </span>
            <span className="text-xl font-semibold tracking-tight">Schedora</span>
          </div>
          <nav className="flex gap-4 text-sm font-medium text-primary">
            <a className="underline-offset-4 hover:underline" href="/api/v1/health/live">
              API health
            </a>
            <a className="underline-offset-4 hover:underline" href="/access">
              Account access
            </a>
          </nav>
        </div>
      </header>
      <main className="mx-auto max-w-5xl px-6 py-14 sm:py-20">
        <h1 className="max-w-3xl text-4xl font-semibold tracking-tight sm:text-5xl">
          Complex Constraints. Simple Schedules.
        </h1>
        <p className="mt-4 text-base text-muted-foreground">
          Intelligent Scheduling &amp; Decision Support Platform
        </p>

        <section
          className="mt-10 rounded-xl border border-border bg-white"
          aria-labelledby="status-title"
        >
          <div className="flex flex-wrap items-center justify-between gap-4 border-b border-border p-6">
            <div>
              <h2 id="status-title" className="text-lg font-semibold">
                Service status
              </h2>
              <p role="status" className="mt-1 text-sm text-muted-foreground">
                {message}
              </p>
            </div>
            <Button
              variant="outline"
              disabled={health.isFetching}
              onClick={() => void health.refetch()}
            >
              Refresh now
            </Button>
          </div>
          <dl className="grid gap-px bg-border sm:grid-cols-2">
            {services.map(([key, name]) => (
              <div key={key} className="flex justify-between gap-3 bg-white px-6 py-5">
                <dt className="font-medium">{name}</dt>
                <dd className="text-sm text-muted-foreground">
                  {report?.checks[key] === "up"
                    ? "Available"
                    : report?.checks[key] === "down"
                      ? "Unavailable"
                      : "Unknown"}
                </dd>
              </div>
            ))}
          </dl>
          <form
            className="flex flex-wrap items-end gap-3 border-t border-border p-6"
            onSubmit={form.handleSubmit(({ seconds }) => setSeconds(seconds))}
            noValidate
          >
            <div>
              <label className="block text-sm font-medium" htmlFor="refresh-seconds">
                Auto-refresh every (seconds)
              </label>
              <input
                id="refresh-seconds"
                type="number"
                min="5"
                max="60"
                aria-invalid={Boolean(form.formState.errors.seconds)}
                aria-describedby={form.formState.errors.seconds ? "refresh-error" : undefined}
                className="mt-1 block w-28 rounded-md border border-border px-3 py-2 text-sm"
                {...form.register("seconds", { valueAsNumber: true })}
              />
            </div>
            <Button type="submit">Apply interval</Button>
            {form.formState.errors.seconds && (
              <p id="refresh-error" className="w-full text-sm text-red-800" role="alert">
                {form.formState.errors.seconds.message}
              </p>
            )}
          </form>
        </section>
      </main>
    </>
  );
}
