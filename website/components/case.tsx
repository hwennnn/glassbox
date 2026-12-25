'use client';

import { useState, type ReactNode } from 'react';

const told = {
  whole: 'This is what you start: one case, one worker, one job. Take it apart and look inside.',
  apart: 'One step of the job, taken apart. The key is a worker: it drives the machine, and each thing it does is printed on the strip.',
  killed:
    'Worker 1 was killed after the bank paid and before it read the answer. Worker 2 read the strip and asked again with the same key. The bank paid once.',
};

/** Holds the drawing, closes and opens it, and kills the worker. Without JavaScript it stays open. */
export function Case({ children }: { children: ReactNode }) {
  const [apart, setApart] = useState(true);
  const [killed, setKilled] = useState(false);
  return (
    <div className="case" data-apart={apart} data-killed={killed}>
      {children}
      <noscript><style>{'.case-buttons { display: none !important }'}</style></noscript>
      <div className="case-panel">
        <div className="case-buttons">
          <button type="button" className="case-kill" onClick={() => { setApart(true); setKilled(!killed); }}>
            {killed ? 'Start the step again' : 'Kill the worker'}
          </button>
          <button type="button" className="case-close" onClick={() => setApart(!apart)}>
            {apart ? 'Put it together' : 'Take it apart'}
          </button>
        </div>
        <p className="case-told" aria-live="polite">{told[!apart ? 'whole' : killed ? 'killed' : 'apart']}</p>
      </div>
    </div>
  );
}
