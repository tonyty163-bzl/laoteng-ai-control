import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "老Teng智能体总控",
  description: "AI 为主、人类把关的业务与研发协同平台",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="zh-CN">
      <body>{children}</body>
    </html>
  );
}
