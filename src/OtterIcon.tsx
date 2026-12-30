let count = 0;

/** The head from assets/icon.svg in one colour, as Decky's own icons are. */
export function OtterIcon() {
  const id = `otterdated-${++count}`; // the mask needs a name of its own wherever the icon is shown
  return (
    <svg viewBox="0 0 24 24" width="1em" height="1em">
      <mask id={id}>
        <path fill="#fff" d="M0 0h24v24H0z"/>
        <circle fill="#000" cx="7" cy="10" r="1.25"/>
        <circle fill="#000" cx="17" cy="10" r="1.25"/>
        <path fill="#000" d="M12 10.9c1.7 0 3 .6 3 1.6 0 1.2-1.7 2.3-3 2.3s-3-1.1-3-2.3c0-1 1.3-1.6 3-1.6Z"/>
        <path d="M12 14.6v1.2M8.3 16.4c1.2 1.5 3.1 1.1 3.7-.6.6 1.7 2.5 2.1 3.7.6M6.2 13.8l-2.6-.5M6.3 15.7l-2.3.6M17.8 13.8l2.6-.5M17.7 15.7l2.3.6" fill="none" stroke="#000" strokeWidth="1" strokeLinecap="round" strokeLinejoin="round"/>
      </mask>
      <path mask={`url(#${id})`} fill="currentColor" d="M12 3.6c2.7 0 5 .9 6.6 2.5.4-.3.9-.4 1.4-.4a2 2 0 0 1 1.3 3.5c.5 1.2.8 2.5.8 3.9 0 5-4.4 7.9-10.1 7.9S1.9 18.1 1.9 13.1c0-1.4.3-2.7.8-3.9A2 2 0 0 1 4 5.7c.5 0 1 .1 1.4.4C7 4.5 9.3 3.6 12 3.6Z"/>
    </svg>
  );
}
