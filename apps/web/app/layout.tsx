import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Open Media Hub",
  description: "A private workspace for media you own or are authorized to process.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
