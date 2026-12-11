import type { Metadata, Viewport } from "next";
import { Inter_Tight, Newsreader, Urbanist } from "next/font/google";
import type { ReactNode } from "react";
import Providers from "@/lib/providers";
import Sidebar from "@/components/sidebar";
import MobileNav from "@/components/mobile-nav";
import { THEME_BOOT_SCRIPT } from "@/lib/theme";
import CommandPalette from "@/components/command-palette";
import { DesktopShell } from "@/components/desktop/desktop-shell";
import { DesktopMountGate } from "@/components/desktop-mount-gate";
import "./globals.css";

const inter = Inter_Tight({ subsets: ["latin"], variable: "--font-inter-tight", display: "swap" });
const urbanist = Urbanist({ subsets: ["latin"], weight: ["700"], variable: "--font-urbanist", display: "swap" });
const newsreader = Newsreader({
  subsets: ["latin"], style: ["normal", "italic"], variable: "--font-newsreader", display: "swap",
});

export const metadata: Metadata = {
  title: { default: "Novel OS", template: "%s · Novel OS" },
  description: "The writing studio that remembers chapter 3.",
  icons: { icon: "/favicon.svg" },
};

export const viewport: Viewport = {
  themeColor: [
    { media: "(prefers-color-scheme: light)", color: "#ffffff" },
    { media: "(prefers-color-scheme: dark)", color: "#121117" },
  ],
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en" className={`${inter.variable} ${urbanist.variable} ${newsreader.variable}`} suppressHydrationWarning>
      <head>
        {/* Apply a stored theme before first paint, so there is no flash. */}
        <script dangerouslySetInnerHTML={{ __html: THEME_BOOT_SCRIPT }} />
      </head>
      <body>
        <Providers>
          <DesktopMountGate>
            <a href="#main"
              className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-[100] focus:rounded-[10px] focus:bg-inverse focus:px-4 focus:py-2 focus:text-[14px] focus:font-semibold focus:text-on-inverse">
              Skip to content
            </a>
            <CommandPalette />
            <div className="flex h-full flex-col md:flex-row">
              <MobileNav />
              <Sidebar />
              <main id="main" tabIndex={-1} className="min-h-0 min-w-0 flex-1 overflow-y-auto outline-none">
                <DesktopShell />
                {children}
              </main>
            </div>
          </DesktopMountGate>
        </Providers>
      </body>
    </html>
  );
}
