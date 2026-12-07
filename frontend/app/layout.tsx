import type { Metadata, Viewport } from "next";
import Header from "@/components/Header";
import TestModeBanner from "@/components/TestModeBanner";
import SwRegister from "@/components/SwRegister";
import LegalFooter from "@/components/LegalFooter";
import { I18nProvider } from "@/lib/i18n";
import { API_URL } from "@/lib/api";
import "./globals.css";

export const metadata: Metadata = {
  title: "SHOWCASE",
  description: "Trust like offline, speed like online",
  manifest: "/manifest.webmanifest",
  icons: { icon: "/icon-192.png", apple: "/icon-192.png" },
};

export const viewport: Viewport = { width: "device-width", initialScale: 1, themeColor: "#0b2545" };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <head>
        {/* Start the API connection while the page loads (QA: mobile LCP ~3 s). */}
        <link rel="preconnect" href={new URL(API_URL).origin} crossOrigin="anonymous" />
      </head>
      <body>
        <I18nProvider>
          <Header />
          <TestModeBanner />
          {children}
          <LegalFooter />
          <SwRegister />
        </I18nProvider>
      </body>
    </html>
  );
}
