import type { Metadata } from "next";
import type { ReactNode } from "react";
import { Shell } from "@/components/shell";
import { AppProvider } from "@/lib/app";
import "./globals.css";

export const metadata: Metadata = {
  title: "VAIDH matter assistant",
  description: "A living legal matter, seen as one person",
  icons: { icon: "data:," },
};

// Sets the theme before the first paint. Light unless dark was chosen.
const theme = `try{if(localStorage.getItem("vaidh.theme")==="dark")document.documentElement.classList.add("dark")}catch{}`;

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en" suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: theme }} />
      </head>
      <body>
        <AppProvider>
          <Shell>{children}</Shell>
        </AppProvider>
      </body>
    </html>
  );
}
