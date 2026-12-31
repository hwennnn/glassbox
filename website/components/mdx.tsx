import type { ComponentProps, ReactNode } from 'react';
import { Accordion as Item, Accordions } from 'fumadocs-ui/components/accordion';
import { CodeBlock, Pre } from 'fumadocs-ui/components/codeblock';
import defaultMdxComponents from 'fumadocs-ui/mdx';
import type { MDXComponents } from 'mdx/types';
import { Mermaid } from '@/components/mermaid';
import { repoFile } from '@/lib/shared';

/** A code block. A title that is a file of the repository links to that file. */
function Code({ title, children, ...props }: ComponentProps<'pre'>) {
  const isFile = /^(lab|ui|tests|docs)\/[\w./-]+$/.test(title ?? '');
  return (
    <CodeBlock
      {...(props as ComponentProps<typeof CodeBlock>)}
      title={isFile ? <a href={repoFile(title!)}>{title}</a> : title}
    >
      <Pre className={title?.startsWith('Recorded run') ? 'w-full whitespace-pre-wrap [overflow-wrap:anywhere]' : undefined}>
        {children}
      </Pre>
    </CodeBlock>
  );
}

/** A question of a lesson: the answer opens on a click, as <details> does on GitHub. */
function Accordion({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <Accordions>
      <Item title={title}>{children}</Item>
    </Accordions>
  );
}

export function getMDXComponents(components?: MDXComponents) {
  return {
    ...defaultMdxComponents,
    pre: Code,
    Accordion,
    Mermaid,
    ...components,
  } satisfies MDXComponents;
}

export const useMDXComponents = getMDXComponents;

declare global {
  type MDXProvidedComponents = ReturnType<typeof getMDXComponents>;
}
