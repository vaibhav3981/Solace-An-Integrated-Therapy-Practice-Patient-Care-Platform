export default function TopBar({ title, action }) {
  return (
    <div className="topbar">
      <div><span className="topbar-kicker">Solace workspace</span><h1>{title}</h1></div>
      <div className="topbar-actions">{action}<span className="topbar-mantra">Mind. Balance. Thrive.</span></div>
    </div>
  );
}
