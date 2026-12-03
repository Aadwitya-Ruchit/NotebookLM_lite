"use client";

import { useState, type FormEvent } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";

import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardFooter,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Magnet } from "@/components/ui/magnet";
import { SpotlightCard } from "@/components/ui/spotlight-card";
import { ApiError } from "@/lib/api/client";
import { useAuth } from "@/lib/auth/auth-context";
import { getSafeRedirectPath, isValidEmail } from "@/lib/validators";

interface AuthFormProps {
  mode: "login" | "register";
}

export function AuthForm({ mode }: AuthFormProps) {
  const router = useRouter();
  const searchParams = useSearchParams();
  const { login, register, clearSessionExpiredFlag } = useAuth();

  const isLogin = mode === "login";
  const registeredNotice = isLogin && searchParams.get("registered") === "1";
  const expiredNotice = isLogin && searchParams.get("expired") === "1";

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);

    if (!isValidEmail(email)) {
      setError("Please enter a valid email address.");
      return;
    }

    if (isLogin) {
      if (password.length < 1 || password.length > 128) {
        setError("Password must be between 1 and 128 characters.");
        return;
      }
    } else {
      if (password.length < 8 || password.length > 128) {
        setError("Password must be between 8 and 128 characters.");
        return;
      }
      if (password !== confirmPassword) {
        setError("Passwords do not match.");
        return;
      }
    }

    setSubmitting(true);
    try {
      if (isLogin) {
        await login(email, password);
        clearSessionExpiredFlag();
        const target = getSafeRedirectPath(searchParams.get("redirect"), "/dashboard");
        router.replace(target);
      } else {
        await register(email, password);
        router.replace("/login?registered=1");
      }
    } catch (err) {
      if (err instanceof ApiError) {
        if (err.status === 429) {
          const wait = err.retryAfterSeconds ? ` Wait ${err.retryAfterSeconds}s and try again.` : "";
          setError(`Too many attempts.${wait}`);
        } else if (err.status === 409) {
          setError("An account with this email already exists.");
        } else if (err.status === 401 && isLogin) {
          setError("Invalid email or password.");
        } else {
          setError(err.detail);
        }
      } else {
        setError("Unable to reach the server. Please check your connection.");
      }
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <SpotlightCard className="w-full">
      <Card className="border-0 bg-transparent shadow-none">
        <CardHeader>
          <CardTitle>{isLogin ? "Sign in" : "Create account"}</CardTitle>
          <CardDescription>
            {isLogin
              ? "Sign in to access your notebooks."
              : "Register a new NotebookLM Lite account."}
          </CardDescription>
        </CardHeader>

      <form onSubmit={handleSubmit} noValidate>
        <CardContent className="space-y-4">
          {registeredNotice && (
            <p role="status" className="rounded-[16px] border border-hairline bg-surface px-4 py-3 text-[14px] text-ink">
              Account created. Please sign in.
            </p>
          )}
          {expiredNotice && (
            <p role="status" className="rounded-[16px] border border-hairline bg-surface px-4 py-3 text-[14px] text-ink">
              Your session expired. Sign in again to continue.
            </p>
          )}
          {error && (
            <p role="alert" className="rounded-[16px] border border-[var(--border-strong)] bg-surface px-4 py-3 text-[14px] font-medium text-ink">
              {error}
            </p>
          )}

          <div className="space-y-1.5">
            <Label htmlFor="email">Email</Label>
            <Input
              id="email"
              type="email"
              autoComplete="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              disabled={submitting}
              placeholder="you@example.com"
            />
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="password">Password</Label>
            <Input
              id="password"
              type="password"
              autoComplete={isLogin ? "current-password" : "new-password"}
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              disabled={submitting}
              placeholder={isLogin ? "Enter password" : "Minimum 8 characters"}
            />
          </div>

          {!isLogin && (
            <div className="space-y-1.5">
              <Label htmlFor="confirmPassword">Confirm password</Label>
              <Input
                id="confirmPassword"
                type="password"
                autoComplete="new-password"
                required
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
                disabled={submitting}
                placeholder="Re-enter password"
              />
            </div>
          )}
        </CardContent>

        <CardFooter className="flex flex-col gap-3 pt-4">
          <Magnet
            wrapperClassName="w-full"
            innerClassName="w-full"
            magnetStrength={5}
            padding={32}
            disabled={submitting}
          >
            <Button type="submit" className="w-full" disabled={submitting}>
              {submitting
                ? isLogin
                  ? "Signing in..."
                  : "Creating account..."
                : isLogin
                  ? "Sign in"
                  : "Create account"}
            </Button>
          </Magnet>
          <p className="text-center text-sm text-muted-foreground">
            {isLogin ? (
              <>
                Need an account?{" "}
                <Link href="/register" className="underline">
                  Register
                </Link>
              </>
            ) : (
              <>
                Already have an account?{" "}
                <Link href="/login" className="underline">
                  Sign in
                </Link>
              </>
            )}
          </p>
        </CardFooter>
      </form>
      </Card>
    </SpotlightCard>
  );
}
