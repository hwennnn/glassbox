import type { BaseLayoutProps } from 'fumadocs-ui/layouts/shared';
import { Mark } from '@/components/mark';
import { appName, repoUrl } from './shared';

export function baseOptions(): BaseLayoutProps {
  return {
    nav: {
      title: (
        <span className="display inline-flex items-center gap-2 text-xl">
          <Mark />
          {appName}
        </span>
      ),
    },
    links: [
      { text: 'Docs', url: '/docs', active: 'nested-url' },
      { text: 'Start', url: '/docs/start' },
      { text: 'Lessons', url: '/docs/lessons/01-first-run', active: 'nested-url' },
    ],
    githubUrl: repoUrl,
  };
}
