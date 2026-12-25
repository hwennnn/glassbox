import { source } from '@/lib/source';
import { notFound } from 'next/navigation';
import { generateOGImage } from 'fumadocs-ui/og';
import { appName, getPageImageUrl } from '@/lib/shared';

export const revalidate = false;

const blue = 'rgb(146, 178, 255)';

/** The logo of the site's header. */
function Logo() {
  return (
    <svg width="56" height="56" viewBox="0 0 24 24">
      <rect x="1" y="1" width="22" height="22" rx="6" fill={blue} fillOpacity="0.14" />
      <path
        d="M6.5 6.5h11v11h-11z M9.5 10.5h5 M9.5 13.5h3"
        fill="none"
        stroke={blue}
        strokeWidth="1.6"
        strokeLinecap="round"
      />
    </svg>
  );
}

export async function GET(_req: Request, { params }: RouteContext<'/og/docs/[...slug]'>) {
  const { slug } = await params;
  const page = source.getPage(slug.slice(0, -1));
  if (!page) notFound();

  return generateOGImage({
    // The docs' first page also stands for the site: the home page shows its image.
    title: page.slugs.length ? page.data.title : 'Take a long-running agent apart',
    description: page.data.description,
    site: appName,
    icon: <Logo />,
    primaryColor: 'rgba(123, 162, 255, 0.35)',
    primaryTextColor: blue,
  });
}

export function generateStaticParams() {
  return source.getPages().map((page) => ({
    lang: page.locale,
    slug: getPageImageUrl(page).segments,
  }));
}
