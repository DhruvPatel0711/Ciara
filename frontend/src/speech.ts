// Speech to text for the question box, on this computer only: what you say is never sent to an online service.
// Browsers that can only do it online are told apart by `available({ processLocally: true })`, and the mic then says so instead.
type Heard = { results: ArrayLike<ArrayLike<{ transcript: string }>> }
type Recogniser = { lang: string; interimResults: boolean; continuous: boolean; processLocally: boolean; start(): void; stop(): void
  onresult: ((e: Heard) => void) | null; onerror: ((e: { error: string }) => void) | null; onend: (() => void) | null }
type Speech = { new (): Recogniser; available?: (o: object) => Promise<string>; install?: (o: object) => Promise<boolean> }

const LANG = 'en-IN'
const PACK = { langs: [LANG], processLocally: true }
const engine = () => { const w = window as unknown as { SpeechRecognition?: Speech; webkitSpeechRecognition?: Speech }; return w.SpeechRecognition ?? w.webkitSpeechRecognition }

/** 'ready': start now. 'download': the browser needs its speech pack first. 'no': this browser cannot do it on this computer. */
export async function speechState(): Promise<'ready' | 'download' | 'no'> {
  const state = await engine()?.available?.(PACK).catch(() => 'unavailable')
  return state === 'available' ? 'ready' : state === 'downloadable' || state === 'downloading' ? 'download' : 'no'
}
export const getSpeechPack = async () => (await engine()?.install?.(PACK).catch(() => false)) ?? false

const PROBLEMS: Record<string, string | undefined> = { aborted: undefined, 'no-speech': 'Nothing was heard.', 'not-allowed': 'The browser blocked the microphone. Allow it for this page, then try again.' }
/** Listens until it is stopped. Gives everything heard so far each time, and at the end what went wrong, if anything. Returns the stop. */
export function listen(onText: (heard: string) => void, onEnd: (problem?: string) => void): () => void {
  const r = new (engine()!)()
  let problem: string | undefined
  Object.assign(r, { lang: LANG, interimResults: true, continuous: true, processLocally: true })
  r.onresult = (e) => onText(Array.from(e.results).map((x) => x[0].transcript).join(' ').replace(/\s+/g, ' ').trim())
  r.onerror = (e) => { problem = e.error in PROBLEMS ? PROBLEMS[e.error] : 'The microphone did not work.' }
  r.onend = () => onEnd(problem)
  r.start()
  return () => r.stop()
}
