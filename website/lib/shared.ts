import { createGetUrl } from 'fumadocs-core/source';

export const appName = 'Glassbox';
export const tagline =
  'A long-running AI agent you can take apart while it works. See what it was told, what it did, and how it comes back when you break it.';
export const docsRoute = '/docs';
export const docsImageRoute = '/og/docs';
export const basePath = process.env.NEXT_PUBLIC_BASE_PATH ?? '';

export const gitConfig = {
  user: 'hwennnn',
  repo: 'glassbox',
  branch: 'main',
};

export const repoUrl = `https://github.com/${gitConfig.user}/${gitConfig.repo}`;

/** A file in the repository on GitHub, for links to source, tests and examples. */
export function repoFile(path: string): string {
  return `${repoUrl}/blob/${gitConfig.branch}/${path}`;
}

const getImageUrl = createGetUrl(docsImageRoute);

export function getPageImageUrl(page: { slugs: string[]; locale?: string }) {
  const segments = [...page.slugs, 'image.png'];

  return { segments, url: getImageUrl(segments, page.locale) };
}
