// A small picture of what a lesson shows, in the colours of a trace. One text for each line of time, one letter
// for each moment: m the model, t the shop, y you, k the engine, h done again, x cut off, r stopped by a rule, z asleep, g right at the end.
// Digits are the size of its memory at each step.
const LINES: Record<number, string[]> = {
  1: ["mtmtyzzmtg"], 2: ["mtmx......", "....mtmtg."], 3: ["mtx.......", "...hmtmtg."], 4: ["mtzzzzzr..", "...mtmtmtg"], 5: ["12345623456"], 6: ["6111161111"], 7: ["mtmzzzzmtg"],
  8: ["mtymtrymtg"], 9: ["mtmrmtmtg."], 10: ["mtg.......", "...rmtmtg."], 11: ["mhmhmhrmtg"], 12: ["mtmtmtmtg.", "mr........"], 13: ["y....y....", ".mtm..mtg."], 14: ["y..y..y...", ".mtmtmtmtg"],
  15: ["tm.rymtg.."], 16: ["2222r4444g"], 17: ["66661112"], 18: ["mz....zmg.", "..tttt....", "..tttt...."], 19: ["mtmz......", "...zmtz...", "......zmtg"],
  20: ["mtmzzzk...", "......mtmg"], 21: ["mtmtx.....", "....hhhg.."], 22: ["mxmxmxr...", ".mtmtmtmtg"], 23: ["kmtg.kr...", ".....kmtg."], 24: ["mtmtyr...."],
};
const KIND: Record<string, string> = { m: "model", t: "tool", y: "person", k: "sys" };
export function Pic({ n }: { n: number }) {
  const lines = LINES[n] ?? ["mtmtmtg"], long = Math.max(...lines.map((l) => l.length)), w = 88 / long, h = lines.length > 2 ? 9 : 11, gap = lines.length > 2 ? 4 : 6, top = (40 - lines.length * h - (lines.length - 1) * gap) / 2;
  return (
    <svg className="pic" viewBox="-4 0 96 40" width="96" height="40" aria-hidden="true">
      {lines.map((line, row) => [...line].map((c, i) => {
        const x = i * w, y = top + row * (h + gap), cx = x + w / 2, cy = y + h / 2, key = `${row}.${i}`;
        if (c === ".") return null;
        if (/\d/.test(c)) { const tall = Number(c) * 5; return <rect key={key} x={x + 1} y={35 - tall} width={w - 2} height={tall} rx="1" className={i && Number(c) < Number(line[i - 1]) ? "p-tool" : "p-model"} />; }
        if (c === "x") return <path key={key} d={`M${cx - 3} ${cy - 3}l6 6m0-6l-6 6`} className="p-cut" />;
        if (c === "r") return <path key={key} d={`M${cx} ${y - 2}v${h + 4}`} className="p-cut" />;
        if (c === "g") return <path key={key} d={`M${cx - 4} ${cy}l3 3 5-6`} className="p-good" />;
        if (c === "z") return <path key={key} d={`M${x} ${cy}h${w}`} className="p-sleep" />;
        if (c === "h") return <rect key={key} x={x + 1.2} y={y + 0.7} width={w - 2.4} height={h - 1.400} rx="1.500" className="p-again" />;
        return c === "y" ? <circle key={key} cx={cx} cy={cy} r={h / 2 - 0.5} className="p-person" /> : <rect key={key} x={x + 0.500} y={y} width={w - 1} height={h} rx="1.500" className={`p-${KIND[c]}`} />;
      }))}
    </svg>
  );
}
