import type { ReactNode } from 'react';
import type { Envelope, Provenance } from '../api/client';
import { clock, formatEnvelope, formatNumber, MISSING, percent, unitLabel } from '../lib/format';

const SHORT: Record<Provenance, string> = {
  SIM_STATE: 'SIM', SENSOR: 'SENSOR', MEASURED: 'MEASURED', SOURCE: 'SOURCE', COMPUTED: 'COMPUTED', ILLUSTRATIVE: 'ASSUMED', UNKNOWN: 'UNKNOWN', UNAVAILABLE: 'NO DATA',
};
const MEANING: Record<Provenance, string> = {
  SIM_STATE: 'State of the physics simulation. A real rover could not know this.',
  SENSOR: 'Reading of a simulated sensor',
  MEASURED: 'Measured on the physical rover',
  SOURCE: 'From a document, data sheet, CAD file or setting',
  COMPUTED: 'Calculated from other values',
  ILLUSTRATIVE: 'Assumed value, not measured',
  UNKNOWN: 'Nobody has measured or modelled this',
  UNAVAILABLE: 'No value right now',
};

export function Badge({ of }: { of: Provenance }) {
  return <span className="badge" data-badge={of} title={MEANING[of]}>{SHORT[of]}</span>;
}

type Format = 'number' | 'clock' | 'percent';

export function Num({ e, digits, as = 'number', className = '' }: { e: Envelope | null | undefined; digits?: number; as?: Format; className?: string }) {
  const known = !!e && e.value !== null;
  const text = as === 'clock' ? clock(known && typeof e.value === 'number' ? e.value : null) : as === 'percent' ? percent(e) : formatEnvelope(e, digits);
  const unit = as === 'number' && known ? unitLabel(e.unit) : '';
  return (
    <span className={`num ${className}`} data-value={known ? JSON.stringify(e.value) : 'null'} data-provenance={e?.provenance ?? 'UNAVAILABLE'}
      title={e ? `${MEANING[e.provenance]}\nSource: ${e.source}` : MEANING.UNAVAILABLE}>
      {text}{unit && <span className="unit">{/^[°%×]/.test(unit) ? unit : `\u2009${unit}`}</span>}
    </span>
  );
}

/** One labelled reading with its provenance. */
export function ValueReadout({ label, e, digits, as, big = false, note }: { label: string; e: Envelope | null | undefined; digits?: number; as?: Format; big?: boolean; note?: ReactNode }) {
  return (
    <div className={big ? 'readout big' : 'readout'}>
      <span className="label">{label}</span>
      <Num e={e} digits={digits} as={as} />
      <Badge of={e?.provenance ?? 'UNAVAILABLE'} />
      {note}
    </div>
  );
}

/** Numbers that share the provenance of the block they come from. */
export function Shared({ v, unit, from, digits, as }: { v: number | null | undefined; unit: string; from: { provenance: Provenance; source: string }; digits?: number; as?: 'clock' }) {
  const known = v !== null && v !== undefined;
  return (
    <span className="num" data-value={known ? String(v) : 'null'} data-provenance={known ? from.provenance : 'UNAVAILABLE'} title={`${MEANING[from.provenance]}\nSource: ${from.source}`}>
      {!known ? MISSING : as === 'clock' ? clock(v) : formatNumber(v, unit, digits)}
      {known && as !== 'clock' && unitLabel(unit) && <span className="unit">{/^[°%×]/.test(unitLabel(unit)) ? unitLabel(unit) : `\u2009${unitLabel(unit)}`}</span>}
    </span>
  );
}

/** Names that contain digits: seeds, versions, hashes, identifiers. Not quantities. */
export const Id = ({ children, title }: { children: ReactNode; title?: string }) => <span className="id" data-id title={title}>{children}</span>;
