import { type ComponentProps, type ReactNode, useId } from "react";
import { ApiError } from "../api/client";

const CONTROL =
  "w-full rounded-md border border-line bg-surface px-3 py-2 text-sm placeholder:text-muted";

type FieldProps = ComponentProps<"input"> & { label: string; hint?: string };

export function Field({ label, hint, ...input }: FieldProps) {
  const id = useId();
  return (
    <div>
      <label htmlFor={id} className="mb-1 block text-sm font-medium">
        {label}
      </label>
      <input
        id={id}
        required
        aria-describedby={hint ? `${id}-hint` : undefined}
        className={CONTROL}
        {...input}
      />
      {hint && (
        <p id={`${id}-hint`} className="mt-1 text-sm text-muted">
          {hint}
        </p>
      )}
    </div>
  );
}

export function Select({ className = "", ...props }: ComponentProps<"select">) {
  return (
    <select
      className={`rounded-md border border-line bg-surface px-2 py-1.5 text-sm ${className}`}
      {...props}
    />
  );
}

const BUTTONS = {
  primary: "bg-brand text-brand-ink hover:opacity-90",
  secondary: "border border-line bg-surface hover:bg-sunken",
  quiet: "text-muted hover:bg-sunken hover:text-ink",
  danger: "border border-bad text-bad hover:bg-bad-wash",
};

type ButtonProps = ComponentProps<"button"> & { kind?: keyof typeof BUTTONS };

export function Button({ kind = "secondary", className = "", ...props }: ButtonProps) {
  return (
    <button
      type="button"
      className={`inline-flex items-center justify-center gap-2 rounded-md px-3 py-1.5 text-sm font-medium whitespace-nowrap disabled:cursor-not-allowed disabled:opacity-50 ${BUTTONS[kind]} ${className}`}
      {...props}
    />
  );
}

export function errorText(error: unknown): string {
  if (!(error instanceof ApiError)) return "Something went wrong. Please try again.";
  if (!error.fields.length) return error.message;
  return `Please check: ${error.fields.join(", ").replaceAll("_", " ")}.`;
}

export function ErrorMessage({ error }: { error: unknown }) {
  if (!error) return null;
  return (
    <p role="alert" className="text-sm text-bad">
      {errorText(error)}
    </p>
  );
}

/** Read a text field from a submitted form. */
export function value(form: FormData, name: string): string {
  return String(form.get(name) ?? "");
}

export function Notice({
  tone = "warn",
  children,
}: {
  tone?: "warn" | "bad";
  children: ReactNode;
}) {
  const look = tone === "bad" ? "bg-bad-wash text-bad" : "bg-warn-wash text-warn";
  return <div className={`rounded-md px-3 py-2 text-sm ${look}`}>{children}</div>;
}
