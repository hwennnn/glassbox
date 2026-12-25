import { useLab } from "./context.ts";
import { Reader } from "./Page.tsx";

const FIRST: [string, string][] = [["docs/README.md", "How it works"], ["docs/ONE-STEP.md", "One step, from start to end"], ["docs/BLOCKS.md", "What stands in the prompt"], ["docs/TRACES.md", "How a trace is made"], ["docs/ORCA-BOTS.md", "How a bot like Orca’s is built"], ["docs/ARCHITECTURE.md", "The plan of the code"]];
// Every page to read, beside the page itself.
export function Guide() {
  const { route, go, catalog } = useLab();
  const open = route.left ?? FIRST[0]![0];
  const Item = ({ path, name, n }: { path: string; name: string; n?: number }) => <button className="pick" aria-current={open === path ? "true" : undefined} onClick={() => go({ left: path, page: undefined, q: undefined })}>{n && <i>{n}</i>}{name}</button>;
  return (
    <div className="reading">
      <nav aria-label="Pages to read">{FIRST.map(([path, name]) => <Item key={path} path={path} name={name} />)}<h3>Lessons</h3>{catalog?.lessons.map((l) => <Item key={l.id} path={l.page} name={l.title} n={l.n} />)}</nav>
      <Reader path={open} go={(to) => go({ left: to.doc, page: to.page, q: to.q })} />
    </div>
  );
}
