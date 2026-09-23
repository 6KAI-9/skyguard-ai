/**
 * Inter, bundled — never fetched.
 *
 * Inter is the spec's named substitute for SF Pro. `@fontsource-variable/inter`
 * ships the font files inside node_modules and Next bundles them, so nothing
 * resolves at runtime. Next's Google font loader would download at build time and, on a
 * cold cache, at request time — section 3 forbids both in the demo path.
 */
import "@fontsource-variable/inter";

export const fontStack =
  '"Inter Variable", ui-sans-serif, system-ui, -apple-system, "Segoe UI", Roboto, sans-serif';
