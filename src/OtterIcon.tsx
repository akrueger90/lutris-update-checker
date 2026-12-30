let count = 0;

/** The head from assets/icon.svg in one colour, as Decky's own icons are. Without whiskers, as they blur when so small. */
export function OtterIcon() {
  const id = `otterdated-${++count}`; // the mask needs a name of its own wherever the icon is shown
  return (
    <svg viewBox="1.5 1.8 21 21" width="1.2em" height="1.2em" style={{ flexShrink: 0 }}>
      <mask id={id}>
        <path fill="#fff" d="M0 0h24v24H0z"/>
        <circle fill="#000" cx="7.2" cy="9.8" r="1.6"/>
        <circle fill="#000" cx="16.8" cy="9.8" r="1.6"/>
        <path fill="#000" d="M12 10.8c2 0 3.5.7 3.5 1.9 0 1.4-1.9 2.6-3.5 2.6s-3.5-1.2-3.5-2.6c0-1.2 1.5-1.9 3.5-1.9Z"/>
        <path d="M12 15v1M7.9 16.4c1.3 1.9 3.5 1.5 4.1-.4.6 1.9 2.8 2.3 4.1.4" fill="none" stroke="#000" strokeWidth="1.4" strokeLinecap="round" strokeLinejoin="round"/>
      </mask>
      <path mask={`url(#${id})`} fill="currentColor" d="M12 3.6c2.7 0 5 .9 6.6 2.5.4-.3.9-.4 1.4-.4a2 2 0 0 1 1.3 3.5c.5 1.2.8 2.5.8 3.9 0 5-4.4 7.9-10.1 7.9S1.9 18.1 1.9 13.1c0-1.4.3-2.7.8-3.9A2 2 0 0 1 4 5.7c.5 0 1 .1 1.4.4C7 4.5 9.3 3.6 12 3.6Z"/>
    </svg>
  );
}
