import type { Metadata } from 'next';
import { Allerta_Stencil, Hanken_Grotesk } from 'next/font/google';
import { Provider } from '@/components/provider';
import { appName, tagline } from '@/lib/shared';
import './global.css';

// Both are under the SIL Open Font License, and next/font serves them from this site.
const text = Hanken_Grotesk({ subsets: ['latin'] });
const display = Allerta_Stencil({ subsets: ['latin'], weight: '400', variable: '--font-display' });

export const metadata: Metadata = {
  metadataBase: new URL(process.env.DOCS_SITE_URL ?? 'https://hwennnn.github.io/glassbox/'),
  title: { default: `${appName}: take a long-running agent apart`, template: `%s · ${appName}` },
  description: tagline,
  // The home page's link preview. A docs page sets its own image.
  openGraph: {
    title: `${appName}: take a long-running agent apart`,
    description: tagline,
    url: '/',
    siteName: appName,
    type: 'website',
    images: { url: '/img/home.png', width: 1200, height: 630, alt: 'The machine of an agent, taken apart into four panes of glass: saw, chose, did, saved' },
  },
  twitter: { card: 'summary_large_image' },
};

export default function Layout({ children }: LayoutProps<'/'>) {
  return (
    <html lang="en" className={`${text.className} ${display.variable}`} suppressHydrationWarning>
      <body className="flex flex-col min-h-screen">
        <Provider>{children}</Provider>
      </body>
    </html>
  );
}
