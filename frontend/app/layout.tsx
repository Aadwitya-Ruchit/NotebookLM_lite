import type { Metadata } from "next";

import { AuthProvider } from "@/lib/auth/auth-context";
import { THEME_INIT_SCRIPT, ThemeProvider } from "@/lib/theme/theme-context";
import "./globals.css";

export const metadata: Metadata = {
  title: "NotebookLM Lite",
  description: "Multi-tenant AI knowledge workspace",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" suppressHydrationWarning className="h-full antialiased">
      <head>
        <script dangerouslySetInnerHTML={{ __html: THEME_INIT_SCRIPT }} />
      </head>
      <body className="min-h-full flex flex-col bg-background text-foreground font-sans">
        <ThemeProvider>
          <AuthProvider>{children}</AuthProvider>
        </ThemeProvider>
      </body>
    </html>
  );
}
