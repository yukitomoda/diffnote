// The link to diffnote on GitHub, at the foot of the page's columns: marked,
// quietly, when a newer version has been released (and then going to it).
import { useStore } from '@nanostores/preact';
import { lib } from './lib.ts';
import { newRelease } from './state/release.ts';

export function GithubLink(props: { class: string; attrs?: Record<string, string | boolean> }) {
  var tag = useStore(newRelease);
  var said = tag ? lib.mf('ui.footer.new_release', { version: tag }) : undefined;
  return <a class={props.class} {...props.attrs} target="_blank" rel="noopener noreferrer" title={said}
    href={tag ? 'https://github.com/yukitomoda/diffnote/releases/latest' : 'https://github.com/yukitomoda/diffnote'}>
    {lib.m('ui.footer.github')}{tag && <span class="diffnote-new-release" data-diffnote-new-release={tag} role="img" aria-label={said} />}
  </a>;
}
