import { llms, loader } from 'fumadocs-core/source';
import { basePath, docsRoute } from './shared';
import { defineDocs } from 'fumadocs-mdx/macro';
import { applyMdxPreset } from 'fumadocs-mdx/config';
import { metaSchema, pageSchema } from 'fumadocs-core/source/schema';
import { rehypeCodeDefaultOptions } from 'fumadocs-core/mdx-plugins/rehype-code';
import { remarkMdxMermaid } from 'fumadocs-core/mdx-plugins/remark-mdx-mermaid';
import { transformerMetaHighlight } from '@shikijs/transformers';

const docs = defineDocs({
  dir: 'content/docs',
  docs: {
    // `source` is the file of the repository that the page is made from.
    schema: pageSchema.extend({ source: pageSchema.shape.title }),
    mdxOptions: applyMdxPreset({
      // ```mermaid fences render through the <Mermaid> client component.
      remarkPlugins: (plugins) => [...plugins, remarkMdxMermaid],
      remarkImageOptions: false,
      rehypeCodeOptions: {
        ...rehypeCodeDefaultOptions,
        // `{3-5}` after the language highlights those lines, so the code stays free of markers.
        transformers: [...(rehypeCodeDefaultOptions.transformers ?? []), transformerMetaHighlight()],
      },
    }),
  },
  meta: {
    schema: metaSchema,
  },
});

export const source = loader({
  baseUrl: docsRoute,
  source: docs.toFumadocsSource(),
  plugins: [],
});

export const docsLlms = llms(source, {
  renderPage: async (page) => `# ${page.data.title} (${page.url})

${await page.data.getText('processed')}`,
  // link to the files under `/llms.mdx`, with the folder that GitHub Pages serves the site from
  renderUrl: (item) => (/^\/.*\.(md|txt)$/.test(item.url) ? `${basePath}/llms.mdx${item.url}` : `${basePath}${item.url}`),
});
