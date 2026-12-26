import { useMutation } from "@tanstack/react-query";
import { Link, Navigate } from "react-router";
import { register, signIn } from "../api/client";
import { useAuth } from "../auth/AuthProvider";
import { Logo } from "../layout/Logo";
import { Button, ErrorMessage, Field, value } from "../ui/forms";

export function SignIn({ mode }: { mode: "login" | "register" }) {
  const { user, setUser } = useAuth();
  const isNew = mode === "register";
  const submit = useMutation({
    mutationFn: (form: FormData) =>
      isNew
        ? register(value(form, "name"), value(form, "email"), value(form, "password"))
        : signIn(value(form, "email"), value(form, "password")),
    onSuccess: setUser,
  });

  if (user) return <Navigate to="/" replace />;
  return (
    <main className="mx-auto grid min-h-screen max-w-6xl items-center gap-x-20 gap-y-10 px-6 py-10 lg:grid-cols-[1fr_22rem]">
      <div>
        <Logo />
        <p className="mt-8 max-w-[16ch] text-5xl leading-[1.05] font-semibold tracking-tight max-lg:text-3xl">
          Ask your database in plain words
        </p>
        <p className="mt-5 max-w-[46ch] text-lg text-muted">
          AI writes the SQL. A safety check reads it before the database does. You see every step,
          and the exact SQL behind each answer.
        </p>
      </div>
      <div>
        <h1 className="mb-6 text-2xl font-semibold tracking-tight">
          {isNew ? "Create your account" : "Sign in"}
        </h1>
        <form
          className="space-y-4"
          onSubmit={(event) => {
            event.preventDefault();
            submit.mutate(new FormData(event.currentTarget));
          }}
        >
          {isNew && <Field label="Name" name="name" autoComplete="name" maxLength={120} />}
          <Field label="Email" name="email" type="email" autoComplete="email" />
          <Field
            label="Password"
            name="password"
            type="password"
            autoComplete={isNew ? "new-password" : "current-password"}
            minLength={isNew ? 12 : 1}
            maxLength={128}
            hint={isNew ? "At least 12 characters" : undefined}
          />
          <ErrorMessage error={submit.error} />
          <Button kind="primary" type="submit" className="w-full py-2" disabled={submit.isPending}>
            {submit.isPending ? "Please wait..." : isNew ? "Create account" : "Sign in"}
          </Button>
        </form>
        <p className="mt-6 text-sm">
          {isNew ? "Already have an account? " : "New here? "}
          <Link
            className="text-brand underline"
            to={isNew ? "/login" : "/register"}
            onClick={submit.reset}
          >
            {isNew ? "Sign in" : "Create an account"}
          </Link>
        </p>
      </div>
    </main>
  );
}
