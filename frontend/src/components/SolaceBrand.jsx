export default function SolaceBrand({ compact = false }) {
  return (
    <div className={`solace-brand${compact ? " compact" : ""}`} aria-label="Solace — Mind. Balance. Thrive.">
      <img src="/assets/solace/brand/solace-mark.svg" alt="" aria-hidden="true" />
      <span className="solace-brand-copy">
        <strong>Solace</strong>
        {!compact && <small>Mind. Balance. Thrive.</small>}
      </span>
    </div>
  );
}
