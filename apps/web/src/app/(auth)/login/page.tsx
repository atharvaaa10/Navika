"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { LoaderCircle } from "lucide-react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import * as z from "zod";

import { AuthLayout, AuthTabs } from "@/components/auth/auth-layout";
import { PasswordInput } from "@/components/auth/password-input";
import { useAuth } from "@/components/providers/auth-provider";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardFooter,
  CardHeader,
} from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { WorkspaceLoading } from "@/components/ui/workspace-loading";
import { apiClient, ApiError } from "@/lib/api";
import { PASSWORD_MAX_LENGTH } from "@/lib/constants";
import { sanitizeRedirectUrl } from "@/lib/url";

const loginSchema = z.object({
  email: z.string().email("Please enter a valid email address"),
  password: z
    .string()
    .min(1, "Password is required")
    .max(
      PASSWORD_MAX_LENGTH,
      `Password cannot exceed ${PASSWORD_MAX_LENGTH} characters`,
    ),
});

type LoginFormValues = z.infer<typeof loginSchema>;

function LoginForm() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const { loginSuccess } = useAuth();
  const [serverError, setServerError] = React.useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = React.useState(false);
  const [isNavigating, startNavigation] = React.useTransition();
  const busy = isSubmitting || isNavigating;

  const {
    register,
    handleSubmit,
    formState: { errors },
  } = useForm<LoginFormValues>({
    resolver: zodResolver(loginSchema),
    defaultValues: {
      email: "",
      password: "",
    },
  });

  const onSubmit = async (data: LoginFormValues) => {
    setServerError(null);
    setIsSubmitting(true);

    try {
      const res = await apiClient<{ access_token: string }>(
        "/api/v1/auth/login",
        {
          method: "POST",
          body: JSON.stringify(data),
        },
      );

      await loginSuccess(res.access_token);
      const nextParam = searchParams.get("next");
      const target = sanitizeRedirectUrl(nextParam);
      startNavigation(() => router.push(target));
    } catch (err) {
      if (err instanceof ApiError) {
        if (err.code === "INVALID_CREDENTIALS") {
          setServerError("Invalid email or password. Please try again.");
        } else if (err.code === "RATE_LIMITED") {
          setServerError(
            "Too many login attempts. Please wait before retrying.",
          );
        } else {
          setServerError(err.message);
        }
      } else {
        setServerError(
          "Unable to connect to service. Please check your connection.",
        );
      }
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <Card className="w-full max-w-[30rem] border bg-card sm:p-2">
      <CardHeader className="space-y-1">
        <h1 className="workspace-section-title">Sign in to Navika</h1>
        <CardDescription>
          Access your mutual fund portfolios, SIP schedules, and financial
          goals.
        </CardDescription>
        <div className="pt-3">
          <AuthTabs active="login" />
        </div>
      </CardHeader>
      <form onSubmit={handleSubmit(onSubmit)} aria-busy={busy}>
        <CardContent className="space-y-4">
          {serverError && (
            <Alert variant="destructive">
              <AlertDescription>{serverError}</AlertDescription>
            </Alert>
          )}

          <div className="space-y-2">
            <Label htmlFor="email">Email</Label>
            <Input
              id="email"
              className="workspace-subtle h-10"
              type="email"
              placeholder="investor@example.com"
              autoComplete="email"
              disabled={busy}
              {...register("email")}
            />
            {errors.email && (
              <p className="text-xs text-destructive">{errors.email.message}</p>
            )}
          </div>

          <div className="space-y-2">
            <Label htmlFor="password">Password</Label>
            <PasswordInput
              id="password"
              placeholder="••••••••"
              autoComplete="current-password"
              disabled={busy}
              {...register("password")}
            />
            {errors.password && (
              <p className="text-xs text-destructive">
                {errors.password.message}
              </p>
            )}
          </div>
        </CardContent>

        <CardFooter className="flex flex-col space-y-4">
          <Button type="submit" className="h-10 w-full" disabled={busy}>
            {busy && (
              <LoaderCircle
                className="size-4 motion-safe:animate-spin"
                aria-hidden="true"
              />
            )}
            {busy ? "Signing in…" : "Sign in"}
          </Button>

          <p className="text-center text-sm text-muted-foreground">
            Don&apos;t have an account?{" "}
            <Link
              href="/register"
              className="font-medium text-primary underline-offset-4 hover:underline"
            >
              Create account
            </Link>
          </p>
        </CardFooter>
      </form>
    </Card>
  );
}

export default function LoginPage() {
  return (
    <AuthLayout>
      <React.Suspense
        fallback={
          <WorkspaceLoading
            label="Loading sign-in…"
            className="min-h-[16rem] w-full max-w-[30rem] rounded-lg border bg-card"
          />
        }
      >
        <LoginForm />
      </React.Suspense>
    </AuthLayout>
  );
}
