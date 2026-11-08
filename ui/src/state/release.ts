// Whether a newer diffnote has been released than the one serving the page:
// asked of GitHub by the page itself, at most once a day (what it said is
// kept in the browser meanwhile). Nothing is said when it can't be told
// (offline, too many asks): updating is up to the reader, and the page only
// marks it, quietly.
import { atom } from 'nanostores';
import { transport } from '../transport.ts';

/** The newer release's tag (`v0.6.0`), if there is one. */
export const newRelease = atom<string | null>(null);

var KEPT = 'diffnote-latest-release';
var DAY = 24 * 60 * 60 * 1000;

/** The numbers of a version (`v1.2.3`, `1.2.3`); null for one that isn't. */
function numbers(version: string): number[] | null {
  var m = /^v?(\d+)\.(\d+)\.(\d+)$/.exec(version.trim());
  return m ? [+m[1], +m[2], +m[3]] : null;
}

/** Whether release `tag` is newer than version `current`. */
export function isNewer(tag: string, current: string): boolean {
  var a = numbers(tag);
  var b = numbers(current);
  if (!a || !b) return false;
  for (var i = 0; i < 3; i++) {
    if (a[i] !== b[i]) return a[i] > b[i];
  }
  return false;
}

/** Looks (once) for a release newer than `current`. */
export function checkRelease(current: string): void {
  var tell = function (tag: string) { newRelease.set(isNewer(tag, current) ? tag : null); };
  var kept: { at: number; tag: string } | null = null;
  try { kept = JSON.parse(localStorage.getItem(KEPT) || 'null'); } catch (e) { kept = null; }
  if (kept && typeof kept.tag === 'string' && Date.now() - kept.at < DAY) { tell(kept.tag); return; }
  if (!transport || !transport.latestRelease) return;
  transport.latestRelease().then(function (tag) {
    if (!tag) return;
    try { localStorage.setItem(KEPT, JSON.stringify({ at: Date.now(), tag: tag })); } catch (e) { /* only not kept */ }
    tell(tag);
  });
}
