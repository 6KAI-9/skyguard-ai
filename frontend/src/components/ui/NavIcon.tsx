/**
 * The sidebar's line icons, drawn here rather than pulled from an icon package:
 * five glyphs do not justify a dependency (CLAUDE.md, "no dependency without
 * justification"). Decorative: the link text names the page.
 */
const PATHS = {
  home: "M3 10.5 12 3l9 7.5V21h-6v-6H9v6H3z",
  folder: "M3 6h6l2 2h10v11H3z",
  pulse: "M3 12h4l2-5 4 10 2-5h6",
  flask: "M9 3h6M10 3v6l-5 9a2 2 0 0 0 1.8 3h10.4a2 2 0 0 0 1.8-3l-5-9V3",
  plus: "M12 5v14M5 12h14",
} as const;

export type IconName = keyof typeof PATHS;

export function NavIcon({ name }: { name: IconName }) {
  return (
    <svg aria-hidden="true" width={18} height={18} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.6} strokeLinecap="round" strokeLinejoin="round">
      <path d={PATHS[name]} />
    </svg>
  );
}
