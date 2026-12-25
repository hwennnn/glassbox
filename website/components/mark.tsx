/** The icon: one pane of the machine, with its dial. app/icon.svg and the app's own favicon have the same shapes. */
export function Mark({ size = 26 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden="true">
      <path d="M5.95 5.14L12.54 3.07L25.96 6.42L19.37 8.49ZM19.37 8.49L25.96 6.42L29.31 11.16L22.72 13.23Z" fill="#58b797"/>
      <path d="M22.72 13.23L29.31 11.16L29.31 24.56L22.72 26.63ZM22.72 26.63L29.31 24.56L25.96 27.62L19.37 29.69Z" fill="#0b6b50"/>
      <path d="M5.95 5.14L19.37 8.49L22.72 13.23L22.72 26.63L19.37 29.69L5.95 26.34L2.6 21.6L2.6 8.2Z" fill="#e3f4ec" stroke="#0b6b50" strokeWidth="2" strokeLinejoin="round"/>
      <g transform="matrix(0.86 0.215 0 1 12.66 17.42)">
      <circle r="7.6" fill="#0c1713"/>
      <path d="M0 0 2.9-4.1" stroke="#e3f4ec" strokeWidth="2.7" strokeLinecap="round"/>
      </g>
    </svg>
  );
}
