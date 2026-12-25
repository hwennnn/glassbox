import { readFile } from 'node:fs/promises';
import path from 'node:path';
import { ImageResponse } from 'next/og';
import { notFound } from 'next/navigation';
import { Mark } from '@/components/mark';
import { appName, getPageImageUrl } from '@/lib/shared';
import { source } from '@/lib/source';

export const revalidate = false;

/** The picture for a shared link to a docs page: its title on the site's night colours, and the icon. */
export async function GET(_req: Request, { params }: RouteContext<'/og/docs/[...slug]'>) {
  const { slug } = await params;
  const page = source.getPage(slug.slice(0, -1));
  if (!page) notFound();
  const display = await readFile(path.join(process.cwd(), 'assets', 'AllertaStencil-Regular.ttf'));

  return new ImageResponse(
    (
      <div style={{ display: 'flex', width: '100%', height: '100%', background: '#07120e', color: '#e4f3ec', borderBottom: '22px solid #2ea27e' }}>
        <div style={{ display: 'flex', flexDirection: 'column', justifyContent: 'space-between', width: 800, padding: '64px 0 56px 72px' }}>
          <div style={{ display: 'flex', flexDirection: 'column' }}>
            <div style={{ fontFamily: 'Display', fontSize: 80, lineHeight: 1.04, letterSpacing: '-0.03em' }}>
              {page.slugs.length ? page.data.title : `${appName} docs`}
            </div>
            <div style={{ marginTop: 28, fontSize: 34, lineHeight: 1.35, color: '#9db5ab' }}>{page.data.description}</div>
          </div>
          <div style={{ fontFamily: 'Display', fontSize: 40, color: '#5fe0b4' }}>{appName}</div>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', flex: 1 }}>
          <Mark size={300} />
        </div>
      </div>
    ),
    { width: 1200, height: 630, fonts: [{ name: 'Display', data: display, weight: 400 }] },
  );
}

export function generateStaticParams() {
  return source.getPages().map((page) => ({
    lang: page.locale,
    slug: getPageImageUrl(page).segments,
  }));
}
