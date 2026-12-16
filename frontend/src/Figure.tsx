// Rest poses of the Hairline figures in frontend/figures/ (regenerate with figures/extract.mjs). Decorative only.
import drawer from './figures/drawer.svg?raw'
import plinth from './figures/plinth.svg?raw'
import slip from './figures/slip.svg?raw'

const SVG = { drawer, plinth, slip }

/** drawer: no file yet · plinth: no result yet · slip: a file could not be read. */
export function Figure({ name }: { name: keyof typeof SVG }) {
  return <span className="figure" aria-hidden dangerouslySetInnerHTML={{ __html: SVG[name] }} />
}
