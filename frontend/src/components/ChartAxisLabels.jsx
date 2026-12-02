export default function ChartAxisLabels({
  first,
  middle,
  last,
  single = false,
  plotStartPercent = 0,
  plotEndPercent = 100,
}) {
  const accessible = single ? String(first) : [first, middle, last].filter(Boolean).join("; ");
  if (single) {
    return <div className="chart-axis-labels single" role="img" aria-label={accessible}><span aria-hidden="true" style={{ left: "50%" }}>{first}</span></div>;
  }
  return <div className="chart-axis-labels" role="img" aria-label={accessible}>
    <span className="first" aria-hidden="true" style={{ left: `${plotStartPercent}%` }}>{first}</span>
    {middle && <span className="middle" aria-hidden="true" style={{ left: "50%" }}>{middle}</span>}
    <span className="last" aria-hidden="true" style={{ left: `${plotEndPercent}%` }}>{last}</span>
  </div>;
}
