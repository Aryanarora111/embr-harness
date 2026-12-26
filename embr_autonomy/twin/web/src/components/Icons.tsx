const P = { width: 16, height: 16, viewBox: '0 0 16 16', fill: 'none', stroke: 'currentColor', strokeWidth: 1.6, strokeLinecap: 'round', strokeLinejoin: 'round', 'aria-hidden': true } as const;
export const Play = () => <svg {...P}><path d="M5 3.2v9.6L12.5 8z" fill="currentColor" /></svg>;
export const Pause = () => <svg {...P}><path d="M5.5 3.5v9M10.5 3.5v9" strokeWidth="2.4" /></svg>;
export const Step = () => <svg {...P}><path d="M4 3.5v9L10 8z" fill="currentColor" /><path d="M12.5 3.5v9" strokeWidth="2" /></svg>;
export const Sun = () => <svg {...P}><circle cx="8" cy="8" r="2.8" /><path d="M8 1.5v1.3M8 13.2v1.3M1.5 8h1.3M13.2 8h1.3M3.4 3.4l.9.9M11.7 11.7l.9.9M3.4 12.6l.9-.9M11.7 4.3l.9-.9" /></svg>;
export const Moon = () => <svg {...P}><path d="M13 9.6A5.6 5.6 0 0 1 6.4 3a5.6 5.6 0 1 0 6.6 6.6z" /></svg>;
export const Layers = () => <svg {...P}><path d="M8 2 14 5.2 8 8.4 2 5.2zM2.4 8.4 8 11.4l5.6-3M2.4 11.2 8 14.2l5.6-3" /></svg>;
export const Info = () => <svg {...P}><circle cx="8" cy="8" r="6.2" /><path d="M8 7.4v3.6M8 5v.1" /></svg>;
export const Panel = ({ side }: { side: 'left' | 'right' }) => <svg {...P}><rect x="1.8" y="2.8" width="12.4" height="10.4" rx="1.6" /><path d={side === 'left' ? 'M6 3v10' : 'M10 3v10'} /></svg>;
export const Close = () => <svg {...P}><path d="m4 4 8 8M12 4l-8 8" /></svg>;
export const Arrow = ({ dir }: { dir: 'up' | 'down' | 'left' | 'right' }) =>
  <svg {...P} style={{ rotate: { up: '0deg', right: '90deg', down: '180deg', left: '270deg' }[dir] }}><path d="M8 13V3.5M4 7.2 8 3.2l4 4" /></svg>;
